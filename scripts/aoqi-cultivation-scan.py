#!/usr/bin/env python3
"""一次只读接口调用采集账号精灵的完整培养状态。

`PetDataService.getMyPets` 返回的背包精灵对象已带 `petBuild` 与各培养系统字段，
无需逐只 `viewSinglePet` 或逐页读取界面。默认只采集最新两个时代（`[灵初]`、
`[神运]`）的精灵；仓库列表只读一次简略列表，仅当仓库里仍有目标时代精灵时再逐只
调用 `viewSinglePet` 补齐详情（相邻请求约 1 秒节流）。

采集内容：等级、战力、六维面板、天赋、星神槽位、星轮、源兽、元魂、专精、装备。
结果写到仓库外 JSON，账号数据不入库。

用法::

    python3 scripts/aoqi-cultivation-scan.py --cdp http://127.0.0.1:9333
    python3 scripts/aoqi-cultivation-scan.py --headless --chromium /path/to/chrome
    python3 scripts/aoqi-cultivation-scan.py --eras 灵初,神运 --out ../aoqi-cultivation-state.json
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import time
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_aoqi_cultivation_scan", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _load_policy():
    path = os.path.join(HERE, "aoqi-cultivation-policy.py")
    spec = importlib.util.spec_from_file_location("aoqi_cultivation_policy_for_scan", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _load_spirits_index():
    path = os.path.join(HERE, "aoqi-spirits-index.py")
    spec = importlib.util.spec_from_file_location("aoqi_spirits_index_for_cultivation_scan", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
POLICY = _load_policy()
REPO = os.path.dirname(HERE)
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-cultivation-state.json")
DEFAULT_ERAS = "灵初,神运"

SCAN_JS_TEMPLATE = r"""
(async () => {
  const A = window.AQLib;
__PET_DATA_HELPERS__
  const SC = A.ServiceContainer;
  const pd = SC.getService('PetDataService');
  const ws = SC.getService('PetWarehouseService');
  const bs = SC.getService('PetBadgeService');
  let dict = null, starGodSvc = null;
  try { dict = SC.getService('PetDictionaryDataService'); } catch (e) {}
  try { starGodSvc = SC.getService('StarGodItemService'); } catch (e) {}
  const eras = __ERAS__;
  const indexEraNames = new Set((__INDEX_ERA_NAMES__ || []).map((x) => String(x || '').replace(/\s+/g, '')));
  const throttleMs = __THROTTLE_MS__;
  const onlyPetIds = __PET_IDS__;
  const allowedPid = (id) => onlyPetIds.length === 0 || onlyPetIds.indexOf(n(id)) >= 0;
  const matchesTarget = (name, pid) => onlyPetIds.length > 0 ? allowedPid(pid) : inEra(name);
  const out = {
    pets: [],
    errs: [],
    eras: eras,
    packCount: 0,
    packTargeted: 0,
    packSkippedOldEra: 0,
    warehouseCount: 0,
    warehouseTargeted: 0,
    warehouseSkippedOldEra: 0,
    warehouseFetched: 0,
    warehouseFailed: 0,
    subsystemCounts: { panel: 0, talent: 0, stargod: 0, astrolabe: 0, sourceBeast: 0, yuanhun: 0, proficient: 0, equipment: 0 },
    stargodCatalog: { items: [], typeRestrictions: {}, inventory: {}, errors: [] },
    balances: { gold: null, diamond: null, goldBean: null, items: {}, sourceItems: {}, errors: [] }
  };
  const petDataHydration = await ensurePetDataHydrated(pd);
  out.petData = petDataHydration;
  if (!petDataHydration.ok) out.errs.push('petdata:' + petDataHydration.error);
  const seen = {};
  const exclCache = {};
  const badgeJobCache = new Map();
  const sourceStarCostCache = new Map();
  const sourceStageCostCache = new Map();
  let allEquipmentCache = null;
  const extraItemIds = new Set();
  const extraSourceIds = new Set();
  const collectCostMaterialIds = (costs) => {
    for (const raw of (costs || [])) {
      try {
        const parts = String(raw || '').split(':');
        const mtype = Number(parts[0]), mid = Number(parts[1]);
        if (!Number.isFinite(mtype) || !Number.isFinite(mid) || mid <= 0) continue;
        if (mtype === 4) extraItemIds.add(mid);
        else if (mtype === 24) extraSourceIds.add(mid);
      } catch (e) {}
    }
  };
  const inEra = (name) => {
    const raw = String(name || '');
    if (indexEraNames.has(raw.replace(/\s+/g, ''))) return true;
    return eras.some((era) => raw.indexOf('[' + era + ']') >= 0);
  };
  const n = (v) => {
    const x = Number(v);
    return Number.isFinite(x) ? x : 0;
  };
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const field = (obj, keys, fallback) => {
    for (const k of keys) {
      try {
        const v = obj[k];
        if (v !== undefined && v !== null) return v;
      } catch (e) {}
    }
    return fallback;
  };

  function readPanel(p) {
    const bp = p && p.battleProperty;
    if (!bp) return null;
    const panel = {
      life: n(bp.maxHP), pa: n(bp.superPhysicalAttack), pd: n(bp.superPhysicalDefence),
      ma: n(bp.superMagicAttack), md: n(bp.superMagicDefence), speed: n(bp.speed)
    };
    if (!(panel.life > 0)) return null;
    const equip = n(bp.equipmentPower);
    if (equip) panel.equipmentPower = equip;
    return panel;
  }
  function readTalent(p) {
    const g = p && p.petBuild && p.petBuild.pro_gifted;
    if (!g) return null;
    return {
      level: n(g.level),
      desc: String((g.gift && g.gift.desc) || p.giftDesc || ''),
      sequence: String(g.sequence || ''),
      starsSequence: String(g.starsSequence || ''),
      effective: g.effective !== false,
      gift: n(p.gift),
      isGiftPerfect: !!p.isGiftPerfect,
      isGiftMaxMatch: !!p.isGiftMaxMatch,
      isGiftMaxLevel: !!p.isGiftMaxLevel,
      hadOpenHigherGift: !!p.hadOpenHigherGift
    };
  }
  function readStargod(p) {
    let sg = null;
    try { sg = p && (p.starGod || (p.petBuild && p.petBuild.pro_stargod && p.petBuild.pro_stargod.stargod)); }
    catch (e) { return { error: (e && e.message) || String(e), slots: [] }; }
    if (!sg) return null;
    const rawSlots = [];
    try {
      const len = Number(sg.slots ? sg.slots.length : 0);
      for (let i = 0; i < len; i++) rawSlots.push(sg.slots[i]);
    } catch (e) { out.errs.push('stargodSlots:' + (e && e.message || e)); }
    const slots = rawSlots.map((s, i) => {
      const st = n(field(s, ['_state', 'state'], 0));
      const defineId = n(field(s, ['_defineId', 'defineId'], 0));
      let changeable = false;
      try { changeable = typeof s.isChangeable === 'function' ? !!s.isChangeable() : !!field(s, ['_changeable', 'changeable'], false); } catch (e) { changeable = false; }
      return {
        state: st,
        index: n(field(s, ['_index', 'index'], i)),
        defineId: defineId,
        level: n(field(s, ['_level', 'level'], 0)),
        quality: st ? n(field(s, ['_quality', 'quality'], 0)) : 0,
        isMaxLevel: !!field(s, ['_isMaxLevel', 'isMaxLevel'], false),
        changeable: changeable
      };
    });
    return {
      slots: slots,
      raw: String(field(p, ['starGodSlotSequence'], '') || ''),
      power: n(field(p, ['curStarGodPower', 'starGodPower'], 0)),
      maxPower: n(field(p, ['maxStarGodPower'], 0)),
      maxLevel: n(p.dictData ? field(p.dictData, ['stargodSlotMaxLevel'], 0) : 0)
    };
  }
  function readAstrolabe(p) {
    const a = p && (p.petAstrolabe || (p.petBuild && p.petBuild.pro_astrolabe && p.petBuild.pro_astrolabe.astrolabe));
    if (!a) return null;
    const chains = Array.isArray(a.chains) ? a.chains : [];
    let slots = 0, lighted = 0, twinkled = 0;
    const senior = [];
    const outChains = chains.map((c, ci) => {
      const cs = Array.isArray(c.slots) ? c.slots : [];
      slots += cs.length;
      const chainIndex = n(c.index != null ? c.index : ci);
      const mapped = cs.map((s, si) => {
        const isLighted = !!s.isLighted;
        const isTwinkled = !!s.isTwinkled;
        let isSenior = cs.length >= 2 && si === cs.length - 1;
        try {
          const pos = s && (s.pos || {});
          const lt = pos.locatedType || pos._locatedType || {};
          const locId = lt.id != null ? lt.id : lt._id;
          if (lt.isSenior || Number(locId) === 2) isSenior = true;
        } catch (e) {}
        const defineId = n(field(s, ['defineId', '_defineId'], 0));
        if (isLighted) lighted++;
        if (isTwinkled) twinkled++;
        if (isSenior) senior.push({chainIndex: chainIndex, slotIndex: si, defineId: defineId,
                                    isLighted: isLighted, isTwinkled: isTwinkled});
        return {
          index: si,
          defineId: defineId,
          isLighted: isLighted,
          isTwinkled: isTwinkled,
          isSenior: isSenior
        };
      });
      return { index: chainIndex, slots: mapped };
    });
    return {
      chainCount: chains.length, slotCount: slots, lightedCount: lighted, twinkledCount: twinkled,
      breakthrough: !!field(p, ['hasAstrolabeBreakthrough'], false),
      canBreakthrough: !!field(p, ['isCanAstrolabeBreakthrough'], false),
      maxTwinkleCounts: n(field(p, ['astrolabeMaxTwinkleCounts'], 0)),
      raw: String(p.petAstrolabeStr || ''), chains: outChains, senior: senior
    };
  }
  function readSourceBeast(p) {
    const se = p && (p.petSacredEquipment || (p.petBuild && p.petBuild.pro_sacredEquipment && p.petBuild.pro_sacredEquipment.sacredEquipment));
    if (!se) return null;
    let svc = null;
    try { svc = SC.getService('SacredEquipmentService'); } catch (e) {}
    const slots = (se.slots || []).map((s) => {
      const info = s.sacredEquipmentInfo || {};
      const defineId = n(s.defineId || info.defineId);
      const starLevel = n(s.starLevel), stageLevel = n(s.stageLevel);
      const maxStarLevel = n(s.maxStarLevel || info.maxStarLevel);
      const maxStageLevel = n(s.maxStageLevel || info.maxStageLevel);
      const starUpgradePlanId = n(s.starUpgradePlanId);
      const stageUpgradePlanId = n(s.stageUpgradePlanId);
      let nextStarCost = [], nextStageCost = [];
      if (svc && starUpgradePlanId > 0 && !(maxStarLevel > 0 && starLevel >= maxStarLevel)) {
        const key = starUpgradePlanId + ':' + starLevel;
        if (sourceStarCostCache.has(key)) nextStarCost = sourceStarCostCache.get(key).slice();
        else {
          let ok = false;
          try {
            nextStarCost = (svc.getStarUpgradeMaterial(starUpgradePlanId, starLevel) || []).map(String);
            ok = true;
          } catch (e) {}
          if (ok) sourceStarCostCache.set(key, nextStarCost.slice());
        }
      }
      if (svc && stageUpgradePlanId > 0 && !(maxStageLevel > 0 && stageLevel >= maxStageLevel)) {
        const key = defineId + ':' + stageUpgradePlanId + ':' + stageLevel;
        if (sourceStageCostCache.has(key)) nextStageCost = sourceStageCostCache.get(key).slice();
        else {
          let ok = false;
          try {
            nextStageCost = (svc.getStageUpgradeMaterial(defineId, stageUpgradePlanId, stageLevel) || []).map(String);
            ok = true;
          } catch (e) {}
          if (ok) sourceStageCostCache.set(key, nextStageCost.slice());
        }
      }
      collectCostMaterialIds(nextStarCost);
      collectCostMaterialIds(nextStageCost);
      return {
        defineId: defineId,
        equipmentName: String(s.equipmentName || info.name || ''),
        sourceId: String(info.sourceId || ''),
        desc: String(info.desc || ''),
        starLevel: starLevel, stageLevel: stageLevel,
        maxStarLevel: maxStarLevel,
        maxStageLevel: maxStageLevel,
        isStarLevelMax: !!s.isStarLevelMax, isStageLevelMax: !!s.isStageLevelMax,
        starUpgradePlanId: starUpgradePlanId, stageUpgradePlanId: stageUpgradePlanId,
        nextStarCost: nextStarCost, nextStageCost: nextStageCost
      };
    });
    return { slotLength: n(se.slotLength || slots.length), raw: String(p.petSacredEquipmentStr || ''), slots: slots };
  }
  function readExclusive(id) {
    if (!id) return null;
    if (Object.prototype.hasOwnProperty.call(exclCache, id)) return exclCache[id];
    let v = null;
    try {
      const d = bs.getBadgeExclusiveDefine(id);
      if (d) {
        v = {
          defineId: n(d._defineId || id), name: String(d._name || ''), effectDesc: String(d._effectDesc || ''),
          battlePower: n(d._battlePower), propsStr: String(d._propsStr || ''),
          materialStrToActivate: String(d._materialStrToActivate || '')
        };
      }
    } catch (e) { out.errs.push('exclusive:' + id + ':' + ((e && e.message) || e)); }
    if (v && v.materialStrToActivate) collectCostMaterialIds(String(v.materialStrToActivate).split('#'));
    exclCache[id] = v;
    return v;
  }
  function readBadgeJob(jobId) {
    if (!jobId) return null;
    if (badgeJobCache.has(jobId)) return badgeJobCache.get(jobId);
    let d = null;
    try { d = bs.getBadgeJobDefine(jobId); } catch (e) { d = null; }
    if (d) badgeJobCache.set(jobId, d);
    return d;
  }
  function readYuanhun(p) {
    const pb = p && (p.petBadge || (p.petBuild && p.petBuild.pro_badge && p.petBuild.pro_badge.badge));
    if (!pb) return null;
    const slots = (pb.slots || []).map((s) => {
      const exId = n(s.exclusiveId);
      const jobId = n(s.jobId);
      const jobLevel = n(s.jobLevel);
      let jobMaxLevel = 0, nextUpgradeMaterial = '';
      const d = readBadgeJob(jobId);
      jobMaxLevel = n(d && d.maxLevel);
      if (d && typeof d.getLevel === 'function' && jobLevel > 0 && jobLevel < jobMaxLevel) {
        try {
          const ld = d.getLevel(jobLevel + 1);
          nextUpgradeMaterial = String(ld && ld.materialStrToUpgrade || '');
        } catch (e) {}
      }
      if (nextUpgradeMaterial) collectCostMaterialIds(nextUpgradeMaterial.split('#'));
      return {
        jobId: jobId, jobLevel: jobLevel, jobMaxLevel: jobMaxLevel,
        nextUpgradeMaterial: nextUpgradeMaterial, exclusiveId: exId,
        isActivateExclusive: !!s.isActivateExclusive, exclusive: readExclusive(exId)
      };
    });
    return { slotLength: n(pb.slotLength || slots.length), raw: String(p.petBadgeStr || ''), slots: slots };
  }
  let equipCatalogCache = null;
  function readEquipCatalog() {
    if (equipCatalogCache) return equipCatalogCache;
    const svc = SC.getService('Equipment4PetService');
    const inv = {}, infos = {};
    if (svc) {
      try {
        const arr = getAllEquipmentCached();
        for (const it of arr) {
          const id = n(it && (it.defineId || it._defineId));
          const lv = n(it && (it.level || it._level));
          if (!id || lv <= 0) continue;
          const k = id + ':' + lv;
          inv[k] = (inv[k] || 0) + 1;
        }
        for (const k of Object.keys(inv)) {
          const id = n(k.split(':')[0]);
          if (!id || infos[id]) continue;
          let info = null;
          try { info = svc.getEquipmentInfoByDefineId(id); } catch (e) { info = null; }
          if (!info) continue;
          let exclusive = false, canEquip = !!info.canEquip;
          try { exclusive = typeof info.isExclusive === 'function' ? !!info.isExclusive() : !!info.exclusive; } catch (e) { exclusive = false; }
          infos[id] = { defineId: id, name: String(info.name || ''), canEquip: canEquip,
                        exclusive: exclusive, equipmentType: n(info.equipmentType || 0), raw: info };
        }
      } catch (e) { out.errs.push('equipmentCatalog:' + ((e && e.message) || e)); }
    }
    equipCatalogCache = { svc: svc, inv: inv, infos: infos };
    return equipCatalogCache;
  }
  function readEquipmentCandidates(p) {
    const cat = readEquipCatalog();
    const svc = cat.svc;
    const candidates = [];
    if (!svc) return candidates;
    for (const key of Object.keys(cat.infos)) {
      const info = cat.infos[key];
      if (!info || !info.canEquip) continue;
      let ok = true;
      if (info.exclusive && info.raw) {
        try { ok = typeof info.raw.validateExclusiveByRace === 'function'
          ? !!info.raw.validateExclusiveByRace(p.dictData || {}) : false; } catch (e) { ok = false; }
      }
      if (!ok) continue;
      const levels = Object.keys(cat.inv)
        .filter((k) => n(k.split(':')[0]) === n(info.defineId) && cat.inv[k] > 0)
        .map((k) => n(k.split(':')[1])).filter((lv) => lv > 0)
        .sort((a, b) => b - a);
      if (!levels.length) continue;
      let count = 0;
      for (const lv of levels) count += n(cat.inv[info.defineId + ':' + lv]);
      candidates.push({ defineId: n(info.defineId), name: info.name || '',
                        equipmentType: n(info.equipmentType || 0),
                        maxLevel: levels[0], levels: levels, count: count });
    }
    return candidates;
  }
  function readStargodCatalog() {
    const cat = { items: [], typeRestrictions: {}, inventory: {}, errors: [] };
    if (!starGodSvc) return cat;
    const ids = new Set();
    for (let id = 1; id <= 200; id++) ids.add(id);
    for (const key of ['GOLD_STARGOD_IDS', 'RED_STARGOD_IDS', 'RED_STARGOD_LIMITED_IDS', 'GOD_JOB_PET_STARGOD_IDS']) {
      try {
        const arr = starGodSvc[key] || [];
        for (const val of arr) {
          const id = n(val && (val.id || val.defineId) ? (val.id || val.defineId) : val);
          if (id > 0) ids.add(id);
        }
      } catch (e) { cat.errors.push('ids:' + key + ':' + ((e && e.message) || e)); }
    }
    for (const id of Array.from(ids).sort((a, b) => a - b)) {
      let it = null;
      try { it = starGodSvc.getStarGodItemById(id); } catch (e) { continue; }
      if (!it) continue;
      try {
        const typeId = n(it._starGodType);
        const entry = { id: id, name: String(it._name || it.name || ''),
                        quality: n(it._quality), starGodType: typeId,
                        changeable: typeId === 24 || typeId === 25,
                        limited: !!it._limited };
        cat.items.push(entry);
      } catch (e) { cat.errors.push('item:' + id + ':' + ((e && e.message) || e)); }
    }
    try {
      const raw = starGodSvc.getStarGodTypeData() || [];
      const list = Array.isArray(raw) ? raw : Object.values(raw);
      for (const t of list) {
        const id = n(t && (t._id || t.id));
        if (!id) continue;
        cat.typeRestrictions[String(id)] = {
          id: id, name: String(t._name || t.name || ''),
          limitJobExclusion: (t._limitJobExclusion || []).map(n).filter((x) => x > 0)
        };
      }
    } catch (e) { cat.errors.push('types:' + ((e && e.message) || e)); }
    for (const it of cat.items) {
      if (it.quality < __STARGOD_MIN_QUALITY__ || it.changeable || it.limited) continue;
      try {
        const qty = n(starGodSvc.getMyItemQuantityById(it.id));
        if (qty > 0) cat.inventory[String(it.id)] = qty;
      } catch (e) { cat.errors.push('qty:' + it.id + ':' + ((e && e.message) || e)); }
    }
    return cat;
  }
  function getAllEquipmentCached() {
    if (allEquipmentCache) return allEquipmentCache;
    let arr = [];
    try {
      const eq = SC.getService('Equipment4PetService');
      if (eq) arr = eq.getAllEquipmentArr() || [];
    } catch (e) { arr = []; }
    allEquipmentCache = arr;
    return allEquipmentCache;
  }
  function readBalances() {
    const outB = { gold: null, diamond: null, goldBean: null, items: {}, sourceItems: {}, errors: [] };
    try {
      const ms = SC.getService('MoneyService');
      if (ms) {
        try { outB.gold = n(ms.getMoneyByMoneytpye(1)); } catch (e) { outB.errors.push('gold:' + ((e && e.message) || e)); }
        try { outB.diamond = n(ms.getMoneyByMoneytpye(2)); } catch (e) { outB.errors.push('diamond:' + ((e && e.message) || e)); }
        try { outB.goldBean = n(ms.getMoneyByMoneytpye(33)); } catch (e) { outB.errors.push('goldBean:' + ((e && e.message) || e)); }
      }
    } catch (e) { outB.errors.push('moneyService:' + ((e && e.message) || e)); }
    try {
      const is = SC.getService('ItemService');
      if (is) {
        const itemIds = [90, 1350, 1384, 1098, 2076, 2078, 3194].concat(Array.from(extraItemIds));
        for (const id of itemIds) {
          try {
            if (id === 90 && starGodSvc) outB.items[String(id)] = n(starGodSvc.getMyItemQuantityById(id));
            else outB.items[String(id)] = n(is.getMyItemQuantityById(id));
          } catch (e) { outB.errors.push('item:' + id + ':' + ((e && e.message) || e)); }
        }
      }
    } catch (e) { outB.errors.push('itemService:' + ((e && e.message) || e)); }
    try {
      if (extraSourceIds.size > 0) {
        const eq = SC.getService('Equipment4PetService');
        if (eq) {
          const want = new Set(Array.from(extraSourceIds).map(String));
          for (const it of getAllEquipmentCached()) {
            const did = String(n(it && (it.defineId || it._defineId)));
            if (!want.has(did)) continue;
            outB.sourceItems[did] = n(outB.sourceItems[did]) + 1;
          }
        }
      }
    } catch (e) { outB.errors.push('sourceItems:' + ((e && e.message) || e)); }
    return outB;
  }
  function readEquipment(p) {
    const eq = p && p.petBuild && p.petBuild.pro_equipment;
    if (!eq) return null;
    const slots = (p.equipmentSlotVec || []).map((s) => {
      const e = s && s.equipment;
      const rawExp = e ? field(e, ['curExp', '_curExp'], null) : null;
      return {
        slotState: n(s && s.slotState),
        equipment: e ? {
          id: n(e.id || e._nEquipmentId),
          defineId: n(e.defineId || e._defineId || e.id || e._nEquipmentId),
          name: String(e.name || e._sName || ''),
          level: n(e.level || e._nLevel),
          curExp: rawExp === null ? null : n(rawExp)
        } : null
      };
    });
    let candidates = [];
    try { candidates = readEquipmentCandidates(p); }
    catch (e) { out.errs.push('equipmentCandidates:' + ((e && e.message) || e)); }
    return {
      effective: eq.effective !== false,
      sequence: String(p.equipmentSlotSequence || eq.sequence || ''),
      power: n(p.equipmentPower), maxPower: n(p.equipmentMaxPower), slots: slots,
      candidates: candidates
    };
  }
  const add = (pet, bag) => {
    try {
      if (!pet || typeof pet !== 'object') {
        out.errs.push('pet:' + bag + ':invalid');
        return false;
      }
      const rid = n(field(pet, ['raceId', '_nRaceId'], 0));
      const pid = n(field(pet, ['id', '_nPetId'], 0));
      const name = String(field(pet, ['name', '_sName'], ''));
      if (!rid || !pid || !matchesTarget(name, pid)) return false;
      const key = bag + ':' + pid;
      if (seen[key]) return false;
      resetPetBuildCache(pet);
      const safeRead = (label, fn) => {
        try { return fn(); }
        catch (e) {
          out.errs.push(label + ':' + pid + ':' + ((e && e.message) || e));
          return null;
        }
      };
      const rec = {
        raceId: rid, id: pid, name: name,
        jobs: safeRead('jobs', () => {
          const d = dict ? dict.getDataItemByRaceId(rid) : null;
          return ((d && d.jobs) || []).map(n).filter((x) => x > 0);
        }),
        starGodUniquePack: safeRead('starGodUniquePack', () =>
          Array.from(pet.starGodUniquePack || []).map(n).filter((x) => x > 0)),
        level: safeRead('level', () => n(field(pet, ['level'], 0) || field(pet, ['_nLevel'], 0))),
        power: safeRead('power', () => n(pet.battlePower || pet._nBattlePower || 0)),
        bag: bag, place: safeRead('place', () => n(pet.place)), isRentPet: safeRead('isRentPet', () => !!pet.isRentPet),
        panel: safeRead('panel', () => readPanel(pet)), talent: safeRead('talent', () => readTalent(pet)),
        stargod: safeRead('stargod', () => readStargod(pet)),
        astrolabe: safeRead('astrolabe', () => readAstrolabe(pet)),
        sourceBeast: safeRead('sourceBeast', () => readSourceBeast(pet)),
        yuanhun: safeRead('yuanhun', () => readYuanhun(pet)),
        proficient: safeRead('proficient', () => ({
          id: n(pet.proficientId), level: n(pet.proficientLevel),
          power: n(pet.proficientPower), maxPower: n(pet.maxProficientPower)
        })),
        equipment: safeRead('equipment', () => readEquipment(pet)),
        guardStoneId: safeRead('guardStoneId', () => n(pet.guardStoneId)),
        isElite: safeRead('isElite', () => !!pet.isElite),
        cultivateCnt: safeRead('cultivateCnt', () => n(pet.cultivateCnt)),
        powerBreakdown: safeRead('powerBreakdown', () => ({
          levelPower: n(pet.curLevelPower), maxLevelPower: n(pet.maxLevelPower),
          giftPower: n(pet.curGiftPower), maxGiftPower: n(pet.maxGiftPower),
          stargodPower: n(pet.curStarGodPower), maxStargodPower: n(pet.maxStarGodPower),
          proficientPower: n(pet.proficientPower), maxProficientPower: n(pet.maxProficientPower),
          equipmentPower: n(pet.equipmentPower), maxEquipmentPower: n(pet.equipmentMaxPower),
          legendaryStonePower: n(pet.legendStonePower), maxLegendaryStonePower: n(pet.legendStoneMaxPower)
        }))
      };
      seen[key] = 1;
      out.pets.push(rec);
      for (const subKey of Object.keys(out.subsystemCounts)) {
        if (rec[subKey]) out.subsystemCounts[subKey]++;
      }
      return true;
    } catch (e) {
      out.errs.push('pet:' + bag + ':' + ((e && e.message) || e));
      return false;
    }
  };

  try {
    const pack = pd.getMyPets(0, true) || [];
    out.packCount = pack.length;
    for (let i = 0; i < pack.length; i++) {
      const p = pack[i];
      try {
        const name = field(p, ['name', '_sName'], '');
        const pid = n(field(p, ['id', '_nPetId'], 0));
        if (matchesTarget(name, pid)) { out.packTargeted++; add(p, 'pack'); }
        else out.packSkippedOldEra++;
      } catch (e) { out.errs.push('pack:item ' + i + ':' + ((e && e.message) || e)); }
    }
  } catch (e) { out.errs.push('pack:' + ((e && e.message) || e)); }

  try {
    const listed = await new Promise((resolve) => {
      let done = false;
      const finish = (v) => { if (done) return; done = true; clearTimeout(t); resolve(v); };
      const t = setTimeout(() => finish({ timeout: true, list: [] }), 8000);
      try { ws.viewAllPetInWarehouse((l) => finish({ list: l || [] })); }
      catch (e) { finish({ list: [], err: (e && e.message) || String(e) }); }
    });
    if (listed.timeout) out.errs.push('warehouse:timeout');
    if (listed.err) out.errs.push('warehouse:' + listed.err);
    const wl = Array.isArray(listed.list) ? listed.list : [];
    out.warehouseCount = wl.length;
    const targeted = [];
    for (let i = 0; i < wl.length; i++) {
      try {
        const it = wl[i];
        const nm = String(field(it, ['_sName', 'name'], ''));
        const wid = n(field(it, ['_nPetId', 'id'], 0));
        if (matchesTarget(nm, wid)) targeted.push(it);
      } catch (e) { out.errs.push('warehouse:list ' + i + ':' + ((e && e.message) || e)); }
    }
    out.warehouseTargeted = targeted.length;
    out.warehouseSkippedOldEra = wl.length - targeted.length;
    const evType = A.PetDataEvent && A.PetDataEvent.VIEW_SINGLE_PET;
    if (evType) {
      for (let i = 0; i < targeted.length; i++) {
        try {
          const item = targeted[i];
          const id = n(field(item, ['_nPetId', 'id'], 0));
          if (!id) { out.warehouseFailed++; continue; }
          const pet = await new Promise((resolve) => {
            let done = false;
            const finish = (v) => {
              if (done) return;
              done = true;
              try { pd.removeEventListener(evType, onEvt); } catch (e) {}
              clearTimeout(t);
              resolve(v);
            };
            const onEvt = (e) => finish((e && e.param && e.param.pet) || null);
            const t = setTimeout(() => finish(null), 6000);
            try {
              pd.addEventListener(evType, onEvt);
              pd.viewSinglePet(id);
            } catch (e) { finish(null); }
          });
          if (pet && add(pet, 'vip')) out.warehouseFetched++;
          else out.warehouseFailed++;
        } catch (e) { out.warehouseFailed++; out.errs.push('warehouse:item ' + i + ':' + ((e && e.message) || e)); }
        if (throttleMs > 0) await sleep(throttleMs);
      }
    } else if (targeted.length) {
      out.errs.push('warehouse: missing VIEW_SINGLE_PET event');
    }
  } catch (e) { out.errs.push('warehouse outer:' + ((e && e.message) || e)); }

  try { out.stargodCatalog = readStargodCatalog(); }
  catch (e) { out.stargodCatalog.errors.push('catalog:' + ((e && e.message) || e)); }
  try { out.balances = readBalances(); }
  catch (e) { out.balances.errors.push('balances:' + ((e && e.message) || e)); }
  return out;
})()
"""


def load_api_module():
    path = os.path.join(HERE, "aoqi-api.py")
    spec = importlib.util.spec_from_file_location("aoqi_api_for_cultivation_scan", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


parse_eras = WRITE_UTILS.parse_eras


def load_index_era_names(eras: list[str]) -> list[str]:
    return _load_spirits_index().index_names_for_eras(eras)


def build_scan_js(eras: list[str], throttle_ms: int, pet_ids: list[int] | None = None,
                  index_era_names: list[str] | None = None) -> str:
    only = sorted({int(x) for x in (pet_ids or []) if int(x) > 0})
    era_names = sorted({str(x) for x in (index_era_names or []) if str(x)})
    return SCAN_JS_TEMPLATE.replace("__PET_DATA_HELPERS__", WRITE_UTILS.PET_DATA_HYDRATION_JS).replace(
        "__ERAS__", json.dumps(eras, ensure_ascii=False)).replace(
        "__INDEX_ERA_NAMES__", json.dumps(era_names, ensure_ascii=False)).replace(
        "__THROTTLE_MS__", str(max(0, int(throttle_ms)))).replace(
        "__PET_IDS__", json.dumps(only)).replace(
        "__STARGOD_MIN_QUALITY__", str(int(POLICY.STARGOD_MIN_USABLE_QUALITY)))


def merge_scan_state(prev: dict | None, new: dict) -> dict:
    """将按 pet_ids 局部重扫的结果合并回上一轮完整快照；其余精灵沿用旧记录。

    prev/new 的 pets 必须是对象列表且每项 id 为正整数；结构非法直接报错，不静默丢弃精灵。
    """
    return WRITE_UTILS.merge_pet_scan_states(prev, new)


def summarize(val: dict) -> dict:
    return {
        "pets": len(val.get("pets") or []),
        "packTargeted": val.get("packTargeted"),
        "warehouseTargeted": val.get("warehouseTargeted"),
        "warehouseSkippedOldEra": val.get("warehouseSkippedOldEra"),
        "warehouseFetched": val.get("warehouseFetched"),
        "warehouseFailed": val.get("warehouseFailed"),
        "subsystemCounts": val.get("subsystemCounts"),
        "stargodCatalogItems": len((val.get("stargodCatalog") or {}).get("items") or []),
        "stargodInventoryKinds": len((val.get("stargodCatalog") or {}).get("inventory") or {}),
        "errs": val.get("errs") or [],
        "elapsedSec": val.get("elapsedSec"),
    }


def scan_result_ok(val: Any) -> bool:
    return (isinstance(val, dict) and isinstance(val.get("pets"), list)
            and not (val.get("errs") or []) and not val.get("warehouseFailed"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="一次只读接口调用采集灵初 / 神运精灵的完整培养状态")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--cdp", help="已登录 H5 浏览器的 CDP 地址（默认复用 127.0.0.1:9333，不重新登录）")
    group.add_argument(
        "--headless",
        action="store_true",
        help="复用共享无头登录会话（首次自动启动，不重复登录）",
    )
    ap.add_argument("--chromium", help="配合 --headless 指定 Chromium 可执行文件")
    ap.add_argument("--eras", default=DEFAULT_ERAS, help=f"只采集这些时代的精灵，逗号分隔（默认 {DEFAULT_ERAS}）")
    ap.add_argument("--throttle-ms", type=int, default=1000, help="仓库目标时代精灵逐只 viewSinglePet 的间隔毫秒数（默认 1000）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}；必须放仓库外）")
    args = ap.parse_args(argv)

    try:
        out_path = WRITE_UTILS.assert_outside_repo(args.out, label="--out", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    eras = parse_eras(args.eras)
    api = load_api_module()
    client = api.AQLibClient(
        cdp=args.cdp,
        headless=bool(args.headless),
        chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"),
        startup_timeout=60,
    )
    started = time.time()
    with client:
        val = client.eval(build_scan_js(eras, args.throttle_ms, index_era_names=load_index_era_names(eras)))
    if not isinstance(val, dict):
        print(json.dumps({"ok": False, "error": "扫描结果不是 JSON 对象", "out": out_path,
                          "outPreserved": os.path.exists(out_path)}, ensure_ascii=False))
        return 2
    val["schema"] = "aoqi-cultivation-state/1"
    val["collectedAt"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    val["elapsedSec"] = round(time.time() - started, 1)
    ok = scan_result_ok(val)
    persisted = WRITE_UTILS.write_scan_snapshot(out_path, val, ok=ok)
    summary = summarize(val)
    summary["out"] = out_path
    summary["ok"] = ok
    if persisted.get("failedOut"):
        summary["failedOut"] = persisted["failedOut"]
    if not ok:
        summary["outPreserved"] = persisted["outPreserved"]
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())