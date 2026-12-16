# -*- coding: utf-8 -*-
"""
Created on Thu Apr 16 12:57:33 2026

@author:  Uwe (UHA) & Jakob (JLA)
"""

"""MIKE-SHE plugin to enable WM-WQ coupling fix 7.
Usage:
  - Set any extra transfer items that are required for your model
  - change LOG_LEVEL below if desired (0 for no logging, 3 for max)
  - attach this plugin to a MIKE-SHE model.
Transfer wm->wq:
  - Find a WM result item that is available as output via the python api
  - Create a WQ species with a telling name
  - Add data to extra_items list in the code below
  - ElementSets: Either equal or WM "BaseGrid" to WQ "WMUZ3DGrid"
"""


import sys
import os

# make sure the wm- and wq- python wrappers can be found, assuming they are in the same directory
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wq_wrapper as wq
import wm_wrapper as wm
import numpy as np
import copy
import datetime

if "d.exe" in sys.executable:
  import MShePyd as ms
else:
  import MShePy as ms

LOG_LEVEL = 2 # 1-3 currently used

# ---- fix2: debugging / safety switches ---------------------------------------------------
SYNC_FIXED_UZ_SZ  = False  # SZ<->UZ copy of fixed(undef) species. Off: quick test showed it wipes UZ states.
GUARD_BAD_READS   = True   # never write back an array that came back from WQ as zero/non-finite where it was non-zero before
RESTORE_LAST_GOOD = False  # test 2: on a bad read, write the last good array back instead of skipping the write
TRACE_CELL        = (80, 50)  # (ix, iy) GRID INDICES of a column to trace (same order as transfer_wq2wm), or None
TRACE_FROM        = datetime.datetime(2020, 5, 11, 15, 0)
TRACE_TO          = datetime.datetime(2020, 5, 13, 12, 0)
TRACE_ITEMS       = ["BC1a_2D", "RD", "LAI", "PWV", "Layers"]
EPS_H             = 1.0e-6 # fix3: WM/WQ time tolerance (h, ~3.6 ms). Avoids a zero-length WQ step from float round-off
LAI_MAX           = 10.0   # clamp for values sent back to MIKE SHE
KC_MAX            = 2.0
trace_n   = None   # column index in WMUZ3DGrid for TRACE_CELL
last_good = {}     # item -> last array that passed the sanity check
wq_iter   = 0      # WQ iterations within the current WM step
# -------------------------------------------------------------------------------------------

items_needed = []
sim_start = None
total_h_wq = 0
ok = True
nref = 0
nuz3 = 0
lluz = 0
nlay = 0
z_top_sz = None
z_bot_sz = None
z_top_uz = None
z_bot_uz = None
z_node   = None
uz_sz_flag = None
depthToPhreaticSurface = 0
saturatedCells_last = None
saturatedCells = None
saturatedVars = {}
saturatedVars_last = {}
S_PER_H = 3600
H_PER_DAY = 24
S_PER_DAY = S_PER_H * H_PER_DAY
MM_PER_M = 1000
TR_SZ2UZ = 1
TR_UZ2SZ = 2
TR_SAT = 3
DEM = None
sz_head_last = None
sz_head      = None

class Transfer:
  """WM-WQ item transfer definition, project specific"""
  def __init__(self, source_item: str, source_elem: str, target_item: str, target_elem: str, fac = 1):
    self.source_item = source_item
    self.source_elem = source_elem
    self.target_item = target_item
    self.target_elem = target_elem
    self.conversion_factor = fac

  def __str__(self):
    return f"{self.source_item} => {self.target_item}"

  def __repr__(self):
    return self.__str__()

"""List of Transfers from WM to WQ, project specific"""
transfers_wm2wq = [
  Transfer(
    source_item = "reference evapotranspiration (OpenMI)",
    source_elem = "BaseGrid",
    target_item = "RefEt: UZ fixed(undef) (matrix phase)",
    target_elem = "WMUZ3DGrid",
    fac = MM_PER_M * S_PER_DAY # convert "back" from m/s to mm/d
  ),
  Transfer(
    source_item = "actual evapotranspiration",
    source_elem = "BaseGrid",
    target_item = "EtA: UZ fixed(undef) (matrix phase)",
    target_elem = "WMUZ3DGrid",
    fac = MM_PER_M * S_PER_DAY # convert "back" from m/s to mm/d
  ),
  Transfer(
    source_item = "root water uptake",
    source_elem = "WMUZ3DGrid",
    target_item = "RootUp: UZ fixed(undef) (matrix phase)",
    target_elem = "WMUZ3DGrid",
    fac = MM_PER_M * S_PER_DAY # convert "back" from m/s to mm/d
  ),
  # Transfer(
  #   source_item = "crop coefficient",
  #   source_elem = "BaseGrid",
  #   target_item = "Kc: UZ fixed(undef) (matrix phase)",
  #   target_elem = "WMUZ3DGrid",
  #   fac = 1
  # )
]


"""List of Transfers from WQ to WM, project specific"""
transfers_wq2wm = [
  Transfer( # LAI
    source_item = "LAI: UZ fixed(undef) (matrix phase)",
    source_elem = "WMUZ3DGrid",
    target_item = 12, # mshe "new" datatype, found in manual. We cannot use the enum ms.paramTypes.[...] before initializing the model.
    target_elem = "BaseGrid"
  ),
  Transfer( # Root depth (hard coded index 1 for this one below!)
   source_item  = "RD: UZ fixed(undef) (matrix phase)",
   source_elem  = "WMUZ3DGrid",
   target_item  = 11, # mshe "new" datatype, found in manual. We cannot use the enum ms.paramTypes.[...] before initializing the model.
   target_elem  = "BaseGrid"
  ),
  Transfer( # Kc
    source_item = "Kc: UZ fixed(undef) (matrix phase)",
    source_elem = "WMUZ3DGrid",
    target_item = 182 , # mshe "new" datatype, found in manual. We cannot use the enum ms.paramTypes.[...] before initializing the model.
    target_elem = "BaseGrid"
  )
]
# transfers_wq2wm = [
#   Transfer( # LAI
#     source_item = 12, # mshe "new" datatype, found in manual. We cannot use the enum ms.paramTypes.[...] before initializing the model.
#     source_elem = "BaseGrid",
#     target_item = "LAI: UZ fixed(undef) (matrix phase)",
#     target_elem = "WMUZ3DGrid"
#   ),
#   Transfer( # Root depth
#     source_item = 11, # mshe "new" datatype, found in manual. We cannot use the enum ms.paramTypes.[...] before initializing the model.
#     source_elem = "BaseGrid",
#     target_item = "RD: UZ fixed(undef) (matrix phase)",
#     target_elem = "WMUZ3DGrid"
#   ),
#   Transfer( # Kc
#     source_item = 182 , # mshe "new" datatype, found in manual. We cannot use the enum ms.paramTypes.[...] before initializing the model.
#     source_elem = "BaseGrid",
#     target_item = "Kc: UZ fixed(undef) (matrix phase)",
#     target_elem = "WMUZ3DGrid"
#   )
# ]
transfers_sums      = [] # items that shall be summed up over all layers, found by naming convention
transfers_conc_sums = [] # species concentrations that shall be used to calculate mass, then sum up over layers and copy result to each layer, found by naming convention
wq2wq_fixed         = [] # fixed (undef) species values that shall be transferred between sz and uz

# for now hard code a few names, may later treat those by a naming convention
copydown_names   = ["LAI", "RD", 
                    "BC1a_2D", "BC1b_2D", "BN1a_2D", "BN1b_2D", 'RD1_2D', 
                    "BC2a_2D", "BC2b_2D", "BN2a_2D", "BN2b_2D", 'RD2_2D',
                    "BC3a_2D", "BC3b_2D", "BN3a_2D", "BN3b_2D", 'RD3_2D',
                    "BC5al_2D", "BC5at_2D", "BC5b_2D", "BN5al_2D", "BN5at_2D", "BN5b_2D", "LAI5_2D"
                    ] # items that shall be copied down from top to all layers (with same name)


def log(l: int, *args):
  """Write to mshe log depending on current LOG_LEVEL"""
  if l <= LOG_LEVEL:
    ms.wm.log(*args)


def in_trace_window():
  if TRACE_CELL is None or trace_n is None:
    return False
  t = ms.wm.currentTime()
  return TRACE_FROM <= t <= TRACE_TO


def wq_get(item, elem, ctx=""):
  """wq.get_values + sanity check against the last good read of the same item.
  Returns (t0, t1, values, bad). bad=True if values are non-finite, or if a column that
  was non-zero at the previous read now comes back all-zero over all layers."""
  t0, t1, v = wq.get_values(item, elem)
  v = np.asarray(v, dtype=float)
  prev = last_good.get(item)
  nonfinite = not np.all(np.isfinite(v))
  lost = np.zeros(0, dtype=int)
  if prev is not None and prev.shape == v.shape and v.ndim == 2:
    lost = np.where(np.any(prev != 0, axis=0) & ~np.any(v != 0, axis=0))[0]
  if nonfinite or lost.size > 0:
    _, _, v2 = wq.get_values(item, elem)  # immediate re-read: is it the read or the state?
    v2 = np.asarray(v2, dtype=float)
    lost2 = int(np.sum(np.any(prev != 0, axis=0) & ~np.any(v2 != 0, axis=0))) if lost.size else 0
    log(1, f"BAD READ [{ctx}] '{item}' wm={ms.wm.currentTime()} t_wq={total_h_wq:.4f}h iter={wq_iter} "
           f"get_t=[{t0:.4f},{t1:.4f}] nonfinite={nonfinite} cols_lost={lost.size}/{v.shape[-1]} "
           f"first={lost[:10].tolist()} trace_col_lost={trace_n in lost} re-read_cols_lost={lost2}")
    # Accept the new values as reference for the next call, so a genuine drop to zero
    # (harvest, plant death) only costs one skipped write and is not flagged forever.
    restore_buf[item] = prev
    if not nonfinite:
      last_good[item] = v.copy()
    return t0, t1, v, True
  last_good[item] = v.copy()
  return t0, t1, v, False


restore_buf = {}  # item -> array before the last bad read


def wq_set_checked(item, elem, values, bad, ctx=""):
  """Write back unless the source read was bad."""
  if bad and GUARD_BAD_READS:
    if RESTORE_LAST_GOOD and restore_buf.get(item) is not None:
      log(1, f"   -> RESTORE pre-bad-read values of '{item}' [{ctx}]")
      wq.set_values(item, elem, restore_buf[item])
    else:
      log(1, f"   -> SKIP write-back '{item}' [{ctx}]")
    return
  wq.set_values(item, elem, values)


def trace(tag):
  """Log the traced column for a few items (bottom->top)."""
  if not in_trace_window():
    return
  parts = []
  for name in TRACE_ITEMS:
    try:
      _, _, v = wq.get_values(f"{name}: UZ fixed(undef) (matrix phase)", "WMUZ3DGrid")
      col = np.asarray(v)[:, trace_n]
      parts.append(f"{name}: top={col[-1]:.5g} min={col.min():.5g} max={col.max():.5g}")
    except Exception as e:
      parts.append(f"{name}: n/a ({e})")
  log(1, f"TRACE {tag} wm={ms.wm.currentTime()} t_wq={total_h_wq:.4f}h iter={wq_iter} | " + " | ".join(parts))


def transfer_wm2wq():
  """Transfer values:
  - WM values that are needed for WQ to run (flows etc.)
  - ExtraItems that are needed for a specific setup"""
  global sz_head_last, sz_head, uz_sz_flag, saturatedCells_last, saturatedCells
  ok = False
  # wm-wq-coupling items, can be transferred verbatim
  for item, el_set in items_needed:
    start, end, values = wm.get_values(item, el_set)
    wq.set_values(item, el_set, values)

  # wm-wq-coupling extra items specific to a setup
  for transfer in transfers_wm2wq:
    _, t, wm_values = wm.get_values(transfer.source_item, transfer.source_elem)
    log(3, transfer)
    if transfer.source_elem == "BaseGrid" and transfer.target_elem == "WMUZ3DGrid":
      # fix2: do not read the WQ array back; build it from scratch (top layer = WM value, rest 0),
      # so a bad WQ read can never be written back here
      nuz = wq.get_element_count("WMUZ2DGrid")
      wq_values = np.zeros((lluz, nuz))
      # wq_values are internal cells only while base grid is 2d including boundary cells
      n = 0
      for i_ref in range(len(wm_values)):
        if wm.is_internal(i_ref):
          wq_values[-1, n] = wm_values[i_ref] * transfer.conversion_factor # -1: top layer
          n += 1
      wq.set_values(transfer.target_item, transfer.target_elem, wq_values)
    elif transfer.source_elem == transfer.target_elem:
      wq.set_values(transfer.target_item, transfer.target_elem, [v * transfer.conversion_factor for v in wm_values])
      log(3, [v * transfer.conversion_factor for v in wm_values])
    else:
      raise Exception(f"Transfer of extra items from WM '{transfer.source_elem}' to WQ '{transfer.target_elem}' not implemented!")

  # retrieve current ground water head for later transfer of fixed species between SZ and UZ
  if sz_head:
    sz_head_last = sz_head
    saturatedCells_last = saturatedCells
  sz_head = wm.get_values("elevation of phreatic surface", "BaseGrid")[-1]
  log(3, "sz_head_last:", sz_head_last)
  log(3, "sz_head:", sz_head)

  ### SATURATION #####
  _, _, saturatedCells = ms.wm.getValues(ms.paramTypes.PHR_DP)  #depth to phreatic surface (negative)
  shp = saturatedCells.shape()
  # log(3,"shp_dime", shp)
  #log(3, "saturatedCells Raw values: ", saturatedCells.value())
  # log(3, "saturatedCellsXX: ", saturatedCells.value())
  # log(3, "saturatedCellsXXX(0,0): ", saturatedCells[0,0])
  # log(3, "saturatedCellsXXX(0,5): ", saturatedCells[0,5])
  # log(3, "saturatedCellsXXX(1,0): ", saturatedCells[1,0])
  # log(3, "saturatedCellsXXX(4,5): ", saturatedCells[4,5])
  #x[2] = 0
  if saturatedCells_last:
    log(3, "saturatedCells_last: ", saturatedCells_last.value())
    for ix in range(shp[0]):
        for iy in range(shp[1]):
          if saturatedCells[ix, iy] > depthToPhreaticSurface :  #### should be ZERO!!!!!
            if int(saturatedCells_last[ix, iy]) == 1 or int(saturatedCells_last[ix, iy]) == 2: # if is cell is already saturated
              saturatedCells[ix, iy] = 2
            else:
              saturatedCells[ix, iy] = 1
          else:
            saturatedCells[ix, iy] = 0
  else:
    for ix in range(shp[0]):
        for iy in range(shp[1]):
          if saturatedCells[ix, iy] > depthToPhreaticSurface :  #### should be ZERO!!!!!
            saturatedCells[ix, iy] = 1
          else:
            saturatedCells[ix, iy] = 0
  log(3, "saturatedCells     : ", saturatedCells.value())

  if sz_head_last:
    tr = transfers_wq2wm[1] # RD, but really just need some dataset for the shape of the array
    _, _, misc_list = wq.get_values(tr.source_item, tr.source_elem)
    uz_sz_flag = np.array(misc_list)
    # wq_values are internal cells only while base grid is 2d including boundary cells
    i_uz = 0
    for i_ref in range(len(sz_head)):
      if wm.is_internal(i_ref):
        #log(3, "z_node:", z_node[:, i_uz])
        sz_h      = sz_head[i_ref]
        sz_h_last = sz_head_last[i_ref]
        uz_sz_flag[:, i_uz] = np.fromiter((TR_SZ2UZ if sz_h < zn < sz_h_last else TR_UZ2SZ if sz_h > zn > sz_h_last else 0 for zn in z_node[:, i_uz]), dtype=float)
        # if any(uz_sz_flag[:, i_uz] != 0):
          # breakpoint()
        i_uz += 1

  ok = True

  log(3, "uz_sz_flag: ", uz_sz_flag)




def transfer_wq2wm():
  """Transfer values:
  - WQ to WM feedback values"""
  ok = False
  # LAI: transfer from "fixed" in WQ to LAI in WM and take care of the different element set
  #      (nUz does _not_ include boundary cells, nRef does!)
  for tr in transfers_wq2wm:
    # log(2,"Source" ,tr.source_elem)
    # log(2,"Target", tr.target_item)
    tStart, tEnd, wq_values, bad = wq_get(tr.source_item, tr.source_elem, "wq2wm")
    # fix7: test the END time. The start time is -1 on every read, also on valid ones
    # (logs: valid get_t=[-1, t_wq], invalid get_t=[-1,-1]); 'tStart < 0' skipped every call.
    if tEnd < 0:
      # fix6: WQ fills UZ items only after a WQ step that included a UZ transport step; after an
      # OL-only step get_values returns zeros with time [-1,-1]. Leave MIKE SHE's values as they are.
      log(3, f"No UZ step in the last WQ step, '{tr.source_item}' not available - skipping wq2wm")
      return
    if bad and GUARD_BAD_READS:
      log(1, f"   -> SKIP wq2wm '{tr.source_item}', MIKE SHE keeps previous values")
      continue
    # fix2: never hand negative / absurd vegetation values to MIKE SHE
    name = tr.source_item.split(":")[0]
    hi = LAI_MAX if name == "LAI" else KC_MAX if name == "Kc" else np.inf
    top = np.clip(np.nan_to_num(wq_values[-1, :], nan=0.0), 0.0, hi)
    n_clip = int(np.sum(top != wq_values[-1, :]))
    if n_clip:
      log(2, f"wq2wm: clipped {n_clip} values of {name} to [0, {hi}]")
    _, _, wm_values = ms.wm.getValues(tr.target_item)
    n = 0
    shp = wm_values.shape()

    # transfer values from ecolab to WM, skip boundary cells as they are not included in UZ WQ cells
    for ix in range(shp[0]):
      for iy in range(shp[1]):
        if ms.wm.gridIsInternal(ix, iy):
          wm_values[ix, iy] = top[n] # use top layer, counting from bottom
          n += 1

    ms.wm.setValues(wm_values)
  ok = True


def transfer_wq2wq():
  """Transfer values:
  - WQ to WQ (aggregation)"""
  # fix6: WQ fills UZ items (fixed and concentration, element set WMUZ3DGrid) only after a WQ step
  # that included a UZ transport step. After an OL-only step (OL AD time step shorter than the UZ AD
  # time step) get_values returns zeros with time [-1,-1]; those must not be processed or written
  # back, they would overwrite the UZ state. RD is read here anyway, so its time tells.
  tr = transfers_wq2wm[1] # RD
  # fix7: test the END time (start time is always -1, see transfer_wq2wm)
  _, tEnd, rd_3d = wq.get_values(tr.source_item, tr.source_elem)
  if tEnd < 0:
    log(3, f"No UZ step in the last WQ step, '{tr.source_item}' not available - skipping wq2wq")
    return
  rd_2d = rd_3d[-1, :]  # only calculated in top layer (?), makes no sense to have different values over depth, copy down not done yet
  ####
  #_, _, PHR_DP = ms.wm.getValues(ms.paramTypes.PHR_DP)  #depth to phreatic surface (negative)
  #log(3,"PHR_DP:", PHR_DP.value())
  #log(3, "saturatedCells2: ", saturatedCells.value())

  ####

  if LOG_LEVEL > 2:
    i_uz = 0
    iref_sz2uzs = []
    iref_uz2szs = []
    for i_ref in range(nref):
      if wm.is_internal(i_ref):
        # fix2: any(...) returns a bool, so the old "== TR_SZ2UZ/TR_UZ2SZ" tests were wrong
        if uz_sz_flag is not None and (uz_sz_flag[:, i_uz] == TR_SZ2UZ).any():
          iref_sz2uzs.append(i_ref + 1) # to mshe 1-based
        if uz_sz_flag is not None and (uz_sz_flag[:, i_uz] == TR_UZ2SZ).any():
          iref_uz2szs.append(i_ref + 1) # to mshe 1-based
        i_uz = i_uz + 1
    #log(3, "Transfer SZ->UZ in points: ", iref_uz2szs)  #????? Uwe's code
    #log(3, "Transfer UZ->SZ in points: ", iref_sz2uzs)  #????? Uwe's code
    log(3, "Transfer UZ->SZ in points: ", iref_uz2szs)
    log(3, "Transfer SZ->UZ in points: ", iref_sz2uzs)


  #saturatedVars = {}
  saturatedVars_last = copy.deepcopy(saturatedVars)
  # if 667< total_h_wq < 669:
  #   log(3,"SatVars_last1:  ", saturatedVars_last)
    
  #log(3, "saturatedCells2: ", saturatedCells.value())
  #log(3, "saturatedVars: ", saturatedVars)
  #log(3, "saturatedVars_last: ", saturatedVars_last)
  for sp_name in wq2wq_fixed:
    log(3, "sp_Name: ", sp_name)
    # Transfer values of fixed (undef) between UZ and SZ.
    #   - When water table falls: Transfer from SZ to those UZ nodes that are now above the water table and were below before
    #   - When water table rises: Transfer to SZ from the lowest UZ node that is now below the water table and was above before
    _, _, uz_values = wq.get_values(f"{sp_name}: UZ fixed(undef) (matrix phase)", "WMUZ3DGrid")
    _, _, sz_values = wq.get_values(f"{sp_name}: SZ fixed(undef) (mobile phase)", "SZ3DGrid")
    #_, _, sz_values2 = wq.get_values(f"{sp_name}: SZ fixed(undef) (mobile phase)", "SZ3DGrid")
    #log(3, sp_name,  ": ", sz_values)
    saturatedVars[sp_name] = sz_values.copy()
    # log(3, "sz_values(0,13):", sz_values[0,13])
    #log(3, "saturatedCells2: ", saturatedCells.value())
    shp_sc = saturatedCells.shape()
    for i_ref in range(nref):
      if wm.is_internal(i_ref):
        #ix, iy = divmod(i_ref+1, 6) ## to mshe 1-based  change value "6" to shp[1]
        ix, iy = divmod(i_ref+1, shp_sc[1]) ## to mshe 1-based  change value "6" to shp[1]

        # log(2,(saturatedCells[ix, iy]))
        # log(2, type(saturatedCells[ix, iy]))
        # saturatedCells[ix, iy] = int(np.nan_to_num(saturatedCells[ix, iy], nan=0))
        # log(2, "New value = ",saturatedCells[ix, iy])
        # if (saturatedCells[ix, iy] == 0):
        #   log(2, (saturatedCells[ix, iy]), "=0, True")
        # else: log(2, "False")

        val = np.nan_to_num(saturatedCells[ix, iy], nan=0)
        log(3, "New value = ",val)
      
        # if (int(saturatedCells[ix, iy]) == 1):
        if (int(val) == 1):
            #log(3,"using new values since index is 1: ",sz_values2[0, ix*shp_sc[1] + iy], "    i_ref=",i_ref,"(",ix,", ",iy,")")
            saturatedVars[sp_name][0, ix*shp_sc[1] + iy] = sz_values[0, ix*shp_sc[1] + iy]
            # if 665< total_h_wq < 667:
            #   log(3,"QQQQQ")
            #   log(3, "value= ", saturatedVars[sp_name])
            #   saturatedVars[sp_name][0, ix*shp_sc[1] + iy] = 2222.2
            #   log(3, "value2= ", saturatedVars[sp_name])
            #   log(3,"QQQQX")
        # if (int(saturatedCells[ix, iy]) == 2):
        if (int(val) == 2):
          if saturatedVars_last:
            # if sp_name=='LAI' and 667< total_h_wq < 669:
            #   log(3,"SatVars_last2 - ", sp_name, ": ", saturatedVars_last[sp_name])
            # log(3,"using old values since index is 2- value = ",saturatedVars_last[sp_name][0, ix*shp_sc[1] + iy], "    i_ref=",i_ref,"(",ix,", ",iy,")")
            saturatedVars[sp_name][0, ix*shp_sc[1] + iy] = saturatedVars_last[sp_name][0, ix*shp_sc[1] + iy]
          else:
            saturatedVars[sp_name][0, ix*shp_sc[1] + iy] = sz_values[0, ix*shp_sc[1] + iy]

    #log(3, "saturatedVars before updating(", sp_name , "): ", saturatedVars[sp_name])

    i_uz = 0
    #log(3, "nref: ", nref)
    for i_ref in range(nref):
      #log(3, "i_ref:", i_ref, "     ", wm.is_internal(i_ref))
      if wm.is_internal(i_ref):
        for ll in range(lluz): # uz nodes, bottom up
          uz_elev = z_node[ll, i_uz]
          if uz_sz_flag[ll, i_uz] == TR_SZ2UZ:
            for i_szlay in reversed(range(nlay)): # all sz layers, top down
              if z_bot_sz[i_szlay, i_ref] < uz_elev < z_top_sz[i_szlay, i_ref]:
                # #use old value if cell was previously saturated !!!!
                # q, r = divmod(i_ref+1, 6) ## to mshe 1-based  change value "6" to shp[1]
                # log(2, shp_sc[1])
                q, r = divmod(i_ref+1, shp_sc[1])
                val_qr = np.nan_to_num(saturatedCells[q, r], nan=0)
                # if (int(saturatedCells[q, r]) == 1) or (int(saturatedCells[q, r]) == 2):
                if (int(val_qr) == 1) or (int(val_qr) == 2):
                    #log(3, "Old value from before saturation: ", saturatedVars[sp_name])
                    #log(3, "Old value from before saturation Value: ", saturatedVars[sp_name][q, r])
                    #log(3, "Old value from before saturation Value: ", saturatedVars[sp_name][0, i_ref])
                    uz_values[ll, i_uz] = saturatedVars[sp_name][0, i_ref]
                    if saturatedVars[sp_name][0, i_ref] != sz_values[i_szlay, i_ref]:
                      log(3, "There is a difference between actual value and stored value. ActValue= ", sz_values[i_szlay, i_ref], "       Used value= ",saturatedVars[sp_name][0, i_ref]),
                # #use old value is cell was previously saturated !!!!
                else: ### using normal logic
                  uz_values[ll, i_uz] = sz_values[i_szlay, i_ref]
                #log(3, "setValue(uz): ", uz_values[ll, i_uz])
                break # uz node cannot be in more than one sz layer
          elif uz_sz_flag[ll, i_uz] == TR_UZ2SZ:
            for i_szlay in reversed(range(nlay)): # all sz layers, top down
              if z_bot_sz[i_szlay, i_ref] < uz_elev < z_top_sz[i_szlay, i_ref]:
                sz_values[i_szlay, i_ref] = uz_values[ll, i_uz]
                #log(3, "setValue(sz): ", sz_values[i_szlay, i_ref])
                break # uz node cannot be in more than one sz layer
            break # only transfer from bottom UZ node to SZ - averaging makes no sense for fixed, but the choice is a bit arbitrary
        i_uz = i_uz + 1

    wq.set_values(f"{sp_name}: UZ fixed(undef) (matrix phase)", "WMUZ3DGrid", uz_values)
    wq.set_values(f"{sp_name}: SZ fixed(undef) (mobile phase)", "SZ3DGrid", sz_values)
    #log(3, "saturatedVars_After set statement (", sp_name , "): ", saturatedVars[sp_name])

  #log(3, "saturatedVars: ", saturatedVars)

  # Calculate the mass from concentration and water content per layer, then sum up across all layers and set that sum in each layer
  log(3, "sum up mass from layers...")
  _, _, uz_wc = ms.wm.getValues(ms.paramTypes.UZ_WC)
  log(3, "UZ_WC")
  log(3, uz_wc)
  log(3, uz_wc.value())
  shp = uz_wc.shape()

  for transfer in transfers_conc_sums:
    log(3, transfer)
    # get values as numpy array
    _, _, wq_values, bad = wq_get(transfer.source_item, transfer.source_elem, "conc_sum")
    if bad and GUARD_BAD_READS:
      log(1, f"   -> SKIP conc-sum into '{transfer.target_item}'")
      continue
    #log(3, '\r\nwq_values before summing:\r\n', wq_values)
    i_uz = 0

    # each 3d cell, skip boundary cells as they are not included in UZ WQ cells
    for ix in range(shp[0]):
      for iy in range(shp[1]):
        if ms.wm.gridIsInternal(ix, iy):
          rd = rd_2d[i_uz]
          z_ground = z_top_uz[-1, i_uz]

          # any roots inside a layer?
          has_roots = np.fromiter((rd > z_ground - z_top_uz[z, i_uz] for z in range(shp[2])), dtype=bool)

          # for convenience extract this column in the same order (bottom up) as the other data
          uz_wc_col = np.fromiter(uz_wc[ix, iy, ::-1], dtype=float)

          # sum up over all layers with roots in them (as requested by customer, interpolation, just black and white)
          sum_z = (uz_wc_col[has_roots] * wq_values[has_roots, i_uz]).sum()
          # if rd > 0 and sum_z > 0:
          #   breakpoint()
          wq_values[ has_roots, i_uz] = sum_z
          wq_values[~has_roots, i_uz] = 0
          i_uz += 1
    #log(3, '\r\nwq_values after summing:\r\n', wq_values)
    wq.set_values(transfer.target_item, transfer.target_elem, wq_values)

  #log(3, "sum up values from layers...")
  # Sum up values of all layers and assign to all layers
  for transfer in transfers_sums:
    log(3, transfer)
    # get values as numpy array
    _, _, wq_values, bad = wq_get(transfer.source_item, transfer.source_elem, "sum")
    if bad and GUARD_BAD_READS:
      log(1, f"   -> SKIP sum into '{transfer.target_item}'")
      continue
    #log(3, wq_values, '\r\n\r\n')
    value_sum = wq_values
    if "p_" in transfer.target_item.lower():  #JLA
      log(3, "Do not sum values") #JLA
    else: #JLA
      wq_values[:] = [sum(col) for col in zip(*wq_values)]  #JLA
    #wq_values[:] = [sum(col) for col in zip(*wq_values)]
    #log(3, wq_values, '\r\n\r\n')
    wq.set_values(transfer.target_item, transfer.target_elem, wq_values)

  # copy values from top layer to all layers below (makes no sense if there is just 1 layer)
  if lluz >= 2:
    log(3, "copy down...")
    for name in copydown_names:
      log(3, name)
      # get values as numpy array
      item = f"{name}: UZ fixed(undef) (matrix phase)"
      tStart, tEnd, wq_values, bad = wq_get(item, "WMUZ3DGrid", "copydown")
      #log(3, wq_values, '\r\n\r\n')
      wq_values[:-1, :] = wq_values[-1, :]
      wq_set_checked(item, "WMUZ3DGrid", wq_values, bad, "copydown")

def postEnterSimulator():
  """After having intialized mshe-WM: Initialize WQ model and WM-WQ coupling"""
  global items_needed, wq2wq_fixed, sim_start, ok, nref, nuz3, lluz, nlay, z_top_sz, z_bot_sz, ol_drain, z_top_uz, z_bot_uz, z_node, DEM
  ok = False
  # breakpoint()
  she_path = ms.wm.getSheFilePath()
  sim_start, _ = ms.wm.simPeriod()
  ok = wq.init(she_path, wm_coup=True)
  if not ok:
    raise Exception("Error initializing WQ")
  ok = wq.openmi_init()
  if not ok:
    raise Exception("Error initializing WQ OpenMi")
  n_items = wq.get_input_exchange_item_count()
  item_names_nos = set()
  item_names_s = set()

  ol_drain = ms.dataset(ms.paramTypes.OLDR_IN_FLX)
  ol_drain.unit("mm/day")

  log(2, "")
  log(2, "Identify items for exchange (plugin)...")
  # - find "needed" items (WM-WQ-coupling)
  # - find items that might need to receive a sum up and be copied to layers
  for i in range(n_items):
    item_id, element_set, _, _, _, _, needed = wq.get_input_exchange_item(i)
    log(2, f"Item: {item_id}")
    if needed:
      items_needed.append([item_id, element_set])
    if element_set == "WMUZ3DGrid":
      if item_id[:2].lower() == "s_":
        item_names_s.add(item_id)
        item_names_s.add("P_" + item_id[2:])  #JLA
    if SYNC_FIXED_UZ_SZ and "UZ fixed(undef)" in item_id:
      wq2wq_fixed.append(item_id[:item_id.find(":")])

  log(2, f"\r\nItems needed for WM-WQ-coupling: {items_needed}")
  log(2, f"\r\nItem candidates for SUM: {item_names_s}")
  log(2, f"\r\nFixed items subject to UZ-SZ-synchronization: {wq2wq_fixed}")

  # Find items that might have to be summed up
  n_items = wq.get_output_exchange_item_count()
  for i in range(n_items):
    item_id, element_set, _, _, _, _ = wq.get_output_exchange_item(i)
    if element_set == "WMUZ3DGrid":
      if item_id[:2].lower() != "s_":
        item_names_nos.add(item_id)
        item_names_nos.add("P_" + item_id[2:])  #JLA

  log(2, f"\r\nItem candidates for SUM input: {item_names_nos}")

  for s_item in item_names_s:
    species_name = s_item[2:s_item.find(":")]
    found = any(s.startswith(f"{species_name}: ") for s in item_names_nos)
    log(3, f"{species_name}: in item_names_nos? ", f"{found}!")
    if found:
      item_name = next(s for s in item_names_nos if s.startswith(f"{species_name}: "))
      transfer = Transfer(
                   source_item = item_name,
                   source_elem = "WMUZ3DGrid",
                   target_item = s_item,
                   target_elem = "WMUZ3DGrid"
                 )
      if "UZ fixed(undef)" in item_name:
        transfers_sums.append(transfer)
      elif "UZ concentration" in item_name:
        transfers_conc_sums.append(transfer)

  log(2, f"\r\nResulting names for plain SUM: {transfers_sums}")
  log(2, f"\r\nResulting names for conc-SUM:  {transfers_conc_sums}")

  all_items = items_needed + [[e.source_item, e.source_elem] for e in transfers_sums] + [[e.source_item, e.source_elem] for e in transfers_conc_sums]
  log(2, f"\r\nAll exchange items:         {all_items}")

  item_list = ";".join(sublist[0] for sublist in all_items)
  log(2, f"\r\nAll exchange items as list: {item_list}")
  wq.openmi_prepare(item_list)
  nuz2 = wq.get_element_count("WMUZ2DGrid")
  nuz3 = wq.get_element_count("WMUZ3DGrid")
  nref = wq.get_element_count("BaseGrid")
  log(3, "nref: ", nref)
  nlay = wq.get_sz_layers()
  log(3, "nlay: ", nlay)
  lluz = int(nuz3 / nuz2)
  log(3, "lluz: ", lluz)

  z_top_sz, z_bot_sz = wm.get_3d_gridinfo()
  # log(3, "\r\nZ-Top_sz:")
  # log(3, z_top_sz[:])
  # log(3, "\r\nZ-Bot_sz:")
  # log(3, z_bot_sz[:])
  z_top_uz, z_bot_uz = wm.get_wmuz_3d_gridinfo()
  z_node = (z_bot_uz + z_top_uz) / 2
  # log(3, "\r\nZ-Top_uz:")
  # log(3, z_top_uz[:])
  # log(3, "\r\nZ-Bot_uz:")
  # log(3, z_bot_uz[:])
  # log(3, "\r\nz_node_uz:")
  # log(3, z_node[:])

  _, _, DEM = ms.wm.getValues(ms.paramTypes.DEM_Z)
  log(3,"DEM:", DEM.value())

  # fix2: column index (WMUZ3DGrid) of TRACE_CELL, same enumeration as transfer_wq2wm
  global trace_n
  if TRACE_CELL is not None:
    shp = DEM.shape()
    n = 0
    for ix in range(shp[0]):
      for iy in range(shp[1]):
        if ms.wm.gridIsInternal(ix, iy):
          if (ix, iy) == tuple(TRACE_CELL):
            trace_n = n
          n += 1
    log(1, f"TRACE_CELL {TRACE_CELL} -> WMUZ3DGrid column {trace_n} (None = not an internal cell)")

  postTimeStep()
  ok = True


def postTimeStep():
  """After a WM time step: Transfer values between WM and WQ and take WQ time steps to catch up with WM"""
  global total_h_wq, ok, wq_iter
  ok = False
  current_wm = ms.wm.currentTime()
  total_h_wm = (current_wm - sim_start).total_seconds() / S_PER_H
  log(3, f"New WM time: {total_h_wm} h")
  wq_iter = 0
  # Note: transferring wm data must not be done more than once per wm time step, otherwise wq gets confused about time stepping!
  wq.set_wm_coupling_time_h(total_h_wm)
  transfer_wm2wq()
  trace("after wm2wq")
  # fix3: tolerance. Without it, round-off (t_wm a hair above t_wq, both printing 58.0000 h)
  # triggered an extra WQ step of length 0, which stopped the run on 13 May 10:00.
  while total_h_wm - total_h_wq > EPS_H:
    log(3, f"Running WQ from {total_h_wq} h ...")
    t_before = total_h_wq
    # fix6: transfer_wq2wq itself skips the sub-steps in which WQ has no valid UZ values (OL-only
    # steps, get_values time [-1,-1]); it runs after every UZ transport step, not only at iter 0.
    transfer_wq2wq()
    trace("after wq2wq")
    # set_ext_sources_wq()
    time_step_h, total_h_wq = wq.perform_time_step()
    wq_iter += 1
    if in_trace_window() or abs(time_step_h - 0.5) > 1e-6:
      log(2, f"WQ step: wm={current_wm} t_wm={total_h_wm:.4f}h  wq {t_before:.4f}->{total_h_wq:.4f}h  dt={time_step_h*60:.2f} min  iter={wq_iter}")
    trace("after WQ step")
  transfer_wq2wm()
  ok = True


def leaveSimulator():
  """WM Simulation completed, stop WQ"""
  wq.terminate(ok)
 