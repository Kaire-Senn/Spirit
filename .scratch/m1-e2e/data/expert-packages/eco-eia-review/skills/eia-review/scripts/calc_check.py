#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
环评数据复核计算工具
用于校核（数据勾稽一致性）与审核（源强核算）阶段的数值验算。

子命令:
    emissions         废气排放量核算（浓度-流量-时间法 / 产污系数法）
    wastewater        废水污染物排放量核算
    water-balance     水平衡闭合与重复利用率复核
    noise             噪声距离衰减预测复核
    noise-superpose   多声源能量叠加（禁止算术相加）
    efficiency        治理效率与进出口浓度一致性验算
    q-value           环境风险 Q 值计算（临界量需自行查 HJ 169-2018 附录B）
    three-accounts    改扩建"三本账"勾稽（现有实际 + 新增 - 削减 = 全厂）
    solvent-balance   VOCs 溶剂平衡闭合复核

示例:
    python calc_check.py emissions --concentration 20 --flow 5000 --hours 2400 --reported 0.24
    python calc_check.py emissions --factor 0.5 --production 1000 --collection 0.9 --efficiency 0.9
    python calc_check.py wastewater --flow 50 --days 300 --concentration 100 --reported 1.5
    python calc_check.py water-balance --input fresh:100,cycle:200 --output drain:80,evap:20
    python calc_check.py noise --source 85 --distance 50 --barrier 5 --ground 2
    python calc_check.py noise-superpose 80,80,75,70
    python calc_check.py efficiency --inlet 200 --outlet 50 --reported 90
    python calc_check.py q-value --items "硫酸:5:100,盐酸:2:50"
    python calc_check.py three-accounts --existing 1.2 --new 0.8 --reduction 0.5 --reported-total 1.4
    python calc_check.py solvent-balance --input "溶剂:100" --output "产品带出:30,回收:20,有组织:5,无组织:8,废活性炭:10"
"""
import argparse
import math
import sys

if sys.platform == "win32":
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

WARN = "[判定] "
OK = "一致"
BAD = "不一致（需核查）"


def _pct(a, b):
    """a 相对 b 的偏差百分比"""
    if b == 0:
        return float("inf")
    return (a - b) / b * 100.0


def _compare(computed, reported, unit, tol=5.0):
    if reported is None:
        return f"{WARN}未提供报告值，无法比对"
    dev = _pct(computed, reported)
    flag = OK if abs(dev) <= tol else BAD
    return (f"{WARN}报告值 {reported:g} {unit} vs 计算值 {computed:.6g} {unit}，"
            f"偏差 {dev:+.2f}% -> {flag}")


def _parse_kv(pairs, label):
    """解析 'a:1,b:2' 形式"""
    out = []
    if not pairs:
        return out
    for item in pairs.split(","):
        item = item.strip()
        if not item:
            continue
        parts = item.split(":")
        if len(parts) != 2:
            raise ValueError(f"{label} 格式错误：'{item}'，应为 名称:数值")
        name = parts[0].strip()
        try:
            value = float(parts[1])
        except ValueError:
            raise ValueError(f"{label} 数值错误：'{item}'")
        out.append((name, value))
    return out


def _parse_triple(text, label):
    """解析 '名称:量:临界量' 形式"""
    out = []
    for item in text.split(","):
        item = item.strip()
        if not item:
            continue
        parts = item.split(":")
        if len(parts) != 3:
            raise ValueError(f"{label} 格式错误：'{item}'，应为 名称:存在量:临界量")
        try:
            q = float(parts[1])
            qc = float(parts[2])
        except ValueError:
            raise ValueError(f"{label} 数值错误：'{item}'")
        if qc <= 0:
            raise ValueError(f"{label} 临界量必须大于 0：'{item}'")
        out.append((parts[0].strip(), q, qc))
    return out


# ------------------------------------------------------------------ emissions
def cmd_emissions(a):
    print("=== 废气排放量核算 ===")
    if a.concentration is not None and a.flow is not None and a.hours is not None:
        gross = a.concentration * a.flow * a.hours * 1e-9  # t/a
        print("方法：浓度-流量-时间法")
        print(f"公式：G = C × Q × T × 10⁻⁹")
        print(f"代入：C={a.concentration:g} mg/m³, Q={a.flow:g} m³/h, T={a.hours:g} h/a")
        print(f"结果：G = {gross:.6g} t/a")
        if a.efficiency is not None:
            out = gross * (1 - a.efficiency)
            print(f"叠加治理效率 {a.efficiency * 100:g}% -> 排放量 {out:.6g} t/a")
        print(_compare(gross, a.reported, "t/a", a.tol))
        return 0

    if a.factor is not None and a.production is not None:
        gross = a.factor * a.production / 1000.0 if a.factor_unit == "kg" else a.factor * a.production
        print("方法：产污系数法")
        unit = "kg/单位" if a.factor_unit == "kg" else "t/单位"
        print(f"公式：产生量 = 产污系数 × 产量  （系数 {a.factor:g} {unit}，产量 {a.production:g}）")
        print(f"产生量 = {gross:.6g} t/a")
        if a.collection is not None and a.efficiency is not None:
            eta = 1 - (1 - a.collection) * (1 - a.efficiency)
            out = gross * (1 - eta)
            print(f"综合去除效率 = 1-(1-{a.collection:g})×(1-{a.efficiency:g}) "
                  f"= {eta * 100:.2f}%  （收集 {a.collection * 100:g}% / 治理 {a.efficiency * 100:g}%）")
            print(f"排放量 = {out:.6g} t/a")
            if a.efficiency is not None and a.collection is None:
                print("[提示] 未提供收集效率，若报告直接用治理效率代替综合效率，核算结果会偏小")
            print(_compare(out, a.reported, "t/a", a.tol))
        elif a.efficiency is not None:
            out = gross * (1 - a.efficiency)
            print(f"[提示] 未提供收集效率，暂按治理效率 {a.efficiency * 100:g}% 计算")
            print(f"排放量 = {out:.6g} t/a")
            print(_compare(out, a.reported, "t/a", a.tol))
        else:
            print(_compare(gross, a.reported, "t/a", a.tol))
        return 0

    print("[错误] 参数不足：需提供 --concentration/--flow/--hours，或 --factor/--production")
    return 2


# ------------------------------------------------------------------ wastewater
def cmd_wastewater(a):
    print("=== 废水污染物排放量核算 ===")
    if a.annual_flow:
        annual = a.annual_flow
        print(f"年废水量（直接给定）= {annual:g} m³/a")
    elif a.flow is not None and a.days is not None:
        annual = a.flow * a.days
        print(f"年废水量 = {a.flow:g} m³/d × {a.days:g} d/a = {annual:g} m³/a")
    else:
        print("[错误] 参数不足：需提供 --annual-flow，或 --flow 与 --days")
        return 2
    if a.concentration is None:
        print("[错误] 缺少 --concentration（污染物浓度 mg/L）")
        return 2
    load = annual * a.concentration * 1e-6  # t/a
    print(f"公式：G = 废水量 × 浓度 × 10⁻⁶")
    print(f"结果：G = {annual:g} × {a.concentration:g} × 10⁻⁶ = {load:.6g} t/a")
    print(_compare(load, a.reported, "t/a", a.tol))
    return 0


# ------------------------------------------------------------------ water balance
def cmd_water_balance(a):
    print("=== 水平衡复核 ===")
    ins = _parse_kv(a.input, "--input")
    outs = _parse_kv(a.output, "--output")
    if not ins or not outs:
        print("[错误] 需同时提供 --input 与 --output，格式：名称:数值,名称:数值")
        return 2

    print("输入项：")
    for n, v in ins:
        print(f"  {n:<16} {v:>12.4g}")
    print("输出项：")
    for n, v in outs:
        print(f"  {n:<16} {v:>12.4g}")

    ti = sum(v for _, v in ins)
    to = sum(v for _, v in outs)
    diff = ti - to
    rel = abs(diff) / ti * 100 if ti else float("inf")
    print(f"\n输入合计 = {ti:.6g}　输出合计 = {to:.6g}　差值 = {diff:.6g}（{rel:.2f}%）")

    cycle = sum(v for n, v in ins if n.lower() in ("cycle", "循环", "循环水", "回用", "循环水量"))
    if cycle == 0:
        cycle = sum(v for n, v in ins if "循环" in n or "回用" in n)
    if cycle > 0:
        print(f"循环水量 = {cycle:.6g}　重复利用率 = {cycle / ti * 100:.2f}%")
    else:
        fresh = sum(v for n, v in ins if n.lower() in ("fresh", "新鲜", "新鲜水"))
        if fresh > 0:
            print(f"新鲜水 = {fresh:.6g}　推算循环水量 = {ti - fresh:.6g}　"
                  f"重复利用率 = {(ti - fresh) / ti * 100:.2f}%")
        else:
            print("[提示] 未识别到循环水/新鲜水项，未能计算重复利用率")

    print(f"{WARN}闭合判定：{'闭合（偏差 ≤1%）' if rel <= 1.0 else '不闭合（数据矛盾，需核查）'}")
    return 0


# ------------------------------------------------------------------ noise
def cmd_noise(a):
    print("=== 噪声距离衰减复核 ===")
    if a.source is None or a.distance is None:
        print("[错误] 需提供 --source（声源声级 dB(A)）与 --distance（预测点距离 m）")
        return 2
    if a.distance <= 0 or a.r0 <= 0:
        print("[错误] 距离必须大于 0")
        return 2

    coef = 20 if a.type == "point" else 10
    dist_att = coef * (math.log10(a.distance) - math.log10(a.r0))
    other = a.ground + a.barrier + a.meteo
    total = dist_att + other
    pred = a.source - total

    typ = "点声源" if a.type == "point" else "线声源"
    print(f"声源类型：{typ}（{'20' if coef == 20 else '10'}·lg(r/r₀)）")
    print(f"公式：Lp(r) = Lp(r₀) − {coef}·lg(r/r₀) + ΔL")
    print(f"代入：Lp(r₀)={a.source:g} dB(A), r={a.distance:g} m, r₀={a.r0:g} m")
    print(f"距离衰减 = {dist_att:.2f} dB")
    print(f"附加衰减：地面 {a.ground:g} + 屏障 {a.barrier:g} + 气象 {a.meteo:g} = {other:.2f} dB")
    print(f"总衰减 = {total:.2f} dB")
    print(f"预测值 Lp({a.distance:g}) = {a.source:g} − {total:.2f} = {pred:.2f} dB(A)")
    print(f"{WARN}能量叠加前单源贡献值；与标准比对时需注意是否叠加背景值与多源贡献")
    if a.reported is not None:
        dev = a.reported - pred
        flag = OK if abs(dev) <= a.tol else BAD
        print(f"{WARN}报告值 {a.reported:g} dB(A) vs 计算值 {pred:.2f} dB(A)，"
              f"偏差 {dev:+.2f} dB -> {flag}")
    return 0


def cmd_noise_superpose(a):
    print("=== 多声源能量叠加 ===")
    try:
        levels = [float(x) for x in a.levels.replace("，", ",").split(",") if x.strip()]
    except ValueError:
        print("[错误] 声级列表格式错误，应为逗号分隔的数字，如 80,80,75,70")
        return 2
    if len(levels) < 2:
        print("[错误] 至少提供 2 个声级值")
        return 2
    total = 10 * math.log10(sum(10 ** (L / 10.0) for L in levels))
    print("公式：L总 = 10·lg( Σ 10^(Li/10) )")
    print(f"输入声级：{', '.join(f'{L:g}' for L in levels)} dB(A)")
    print(f"叠加结果 L总 = {total:.2f} dB(A)")
    print(f"[对照] 算术相加为 {sum(levels):g} dB(A) —— 该做法错误，不得使用；"
          f"最大值取大法为 {max(levels):g} dB(A)")
    if a.reported is not None:
        dev = a.reported - total
        flag = OK if abs(dev) <= a.tol else BAD
        print(f"{WARN}报告值 {a.reported:g} dB(A) vs 计算值 {total:.2f} dB(A)，"
              f"偏差 {dev:+.2f} dB -> {flag}")
    return 0


# ------------------------------------------------------------------ efficiency
def cmd_efficiency(a):
    print("=== 治理效率一致性验算 ===")
    if a.inlet is None or a.outlet is None:
        print("[错误] 需提供 --inlet（进口浓度）与 --outlet（出口浓度）")
        return 2
    if a.inlet <= 0:
        print("[错误] 进口浓度必须大于 0")
        return 2
    eta = (a.inlet - a.outlet) / a.inlet * 100
    print(f"公式：η = (C进 − C出) / C进 × 100%")
    print(f"代入：C进={a.inlet:g}, C出={a.outlet:g}  ->  η = {eta:.2f}%")
    if a.reported is not None:
        dev = a.reported - eta
        flag = OK if abs(dev) <= a.tol else BAD
        print(f"{WARN}报告效率 {a.reported:g}% vs 由浓度反算 {eta:.2f}%，"
              f"偏差 {dev:+.2f} 个百分点 -> {flag}")
        if abs(dev) > a.tol:
            implied = a.inlet * (1 - a.reported / 100)
            print(f"[提示] 若按报告效率 {a.reported:g}%，出口浓度应为 {implied:.4g}，"
                  f"与报告写的 {a.outlet:g} 不符")
    return 0


# ------------------------------------------------------------------ Q value
def cmd_q_value(a):
    print("=== 环境风险 Q 值计算 ===")
    items = _parse_triple(a.items, "--items")
    if not items:
        print("[错误] 需提供 --items，格式：名称:存在量:临界量,名称:存在量:临界量")
        return 2
    print(f"{'物质':<20}{'存在量 q(t)':>14}{'临界量 Q(t)':>14}{'q/Q':>12}")
    q_sum = 0.0
    for name, q, qc in items:
        ratio = q / qc
        q_sum += ratio
        print(f"{name:<20}{q:>14.4g}{qc:>14.4g}{ratio:>12.4g}")
    print(f"\nQ = Σ(q/Q) = {q_sum:.6g}")
    if q_sum >= 1:
        print(f"{WARN}Q ≥ 1，须设置环境风险专项评价，并按 HJ 169-2018 开展风险评价")
    else:
        print(f"{WARN}Q < 1，风险物质识别仍需完整（含危废暂存间物料、储罐、在线量）")
    print("[提醒] 临界量必须以《建设项目环境风险评价技术导则》(HJ 169-2018) 附录 B 为准核实，"
          "本工具不内置临界量表。")
    return 0


# ------------------------------------------------------------- three accounts
def cmd_three_accounts(a):
    print("=== 改扩建项目“三本账”勾稽 ===")
    if a.existing is None or a.new is None:
        print("[错误] 参数不足：需提供 --existing（现有实际排放量）与 --new（新增预测排放量）")
        return 2
    reduction = a.reduction if a.reduction is not None else 0.0
    computed = a.existing + a.new - reduction
    print("公式：全厂排放量（改扩建后）= 现有实际排放量 + 新增预测排放量 − “以新带老”削减量")
    print(f"代入：现有 {a.existing:g} + 新增 {a.new:g} − 削减 {reduction:g} = {computed:.6g} t/a")
    if a.reduction is None:
        print("[提示] 未提供削减量，暂按 0 计；改扩建项目存在“以新带老”任务时必须计入")
    print(f"[核查点] 现有工程实际排放量应取实测核算值，不得用原环评预测值冒充实际量")
    print(f"[核查点] 削减量应与淘汰/替换装置一一对应，未落实的削减量不得计入")
    print(_compare(computed, a.reported_total, "t/a", a.tol))
    return 0


# ------------------------------------------------------------- solvent balance
def cmd_solvent_balance(a):
    print("=== VOCs 溶剂平衡闭合复核 ===")
    ins = _parse_kv(a.input, "--input")
    outs = _parse_kv(a.output, "--output")
    if not ins or not outs:
        print("[错误] 需同时提供 --input 与 --output，格式：名称:数值,名称:数值")
        return 2

    print("投入项：")
    for n, v in ins:
        print(f"  {n:<16} {v:>12.4g}")
    print("去向项：")
    for n, v in outs:
        print(f"  {n:<16} {v:>12.4g}")

    ti = sum(v for _, v in ins)
    to = sum(v for _, v in outs)
    diff = ti - to
    rel = abs(diff) / ti * 100 if ti else float("inf")
    print(f"\n投入合计 = {ti:.6g}　去向合计 = {to:.6g}　差值 = {diff:.6g}（{rel:.2f}%）")

    unorg = sum(v for n, v in outs if "无组织" in n or "逸散" in n)
    solid = sum(v for n, v in outs if "固废" in n or "活性炭" in n or "废溶剂" in n)
    if unorg == 0:
        print("[判定] 未列无组织排放项 —— 高频硬伤：VOCs 无组织排放（车间逸散、储罐呼吸、装卸损耗）不得漏算")
    elif unorg / ti < 0.05:
        print(f"[提示] 无组织占投入量 {unorg / ti * 100:.1f}%，低于常见区间 5%–20%，需说明收集措施依据")
    if solid == 0:
        print("[判定] 未列固废吸附/废溶剂项 —— 高频硬伤：废活性炭、废溶剂吸附的 VOCs 不得漏算")
    else:
        print(f"[提示] 固废吸附/废溶剂量 {solid:.4g}，可与废活性炭产生量×吸附容量（20%–30%）互核量级")

    print(f"{WARN}闭合判定：{'闭合（偏差 ≤5%）' if rel <= 5.0 else '不闭合（去向缺失，需核查去向说明是否成立）'}")
    return 0


# ------------------------------------------------------------------ main
def main():
    p = argparse.ArgumentParser(description="环评数据复核计算工具",
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    e = sub.add_parser("emissions", help="废气排放量核算")
    e.add_argument("--concentration", type=float, help="排放浓度 mg/m³")
    e.add_argument("--flow", type=float, help="烟气量 m³/h")
    e.add_argument("--hours", type=float, help="年运行时数 h/a")
    e.add_argument("--factor", type=float, help="产污系数")
    e.add_argument("--factor-unit", dest="factor_unit", choices=["kg", "t"], default="kg",
                   help="产污系数单位（默认 kg/单位产品）")
    e.add_argument("--production", type=float, help="产品产量（或原辅料用量）")
    e.add_argument("--collection", type=float, help="收集效率 0-1")
    e.add_argument("--efficiency", type=float, help="治理效率 0-1")
    e.add_argument("--reported", type=float, help="报告给出的排放量 t/a，用于比对")
    e.add_argument("--tol", type=float, default=5.0, help="允许偏差 %（默认 5）")
    e.set_defaults(func=cmd_emissions)

    w = sub.add_parser("wastewater", help="废水污染物排放量核算")
    w.add_argument("--flow", type=float, help="日废水量 m³/d")
    w.add_argument("--days", type=float, help="年运行天数 d/a")
    w.add_argument("--annual-flow", type=float, help="年废水量 m³/a（与 flow/days 二选一）")
    w.add_argument("--concentration", type=float, help="污染物浓度 mg/L")
    w.add_argument("--reported", type=float, help="报告值 t/a")
    w.add_argument("--tol", type=float, default=5.0)
    w.set_defaults(func=cmd_wastewater)

    wb = sub.add_parser("water-balance", help="水平衡闭合复核")
    wb.add_argument("--input", required=True, help="输入项，如 fresh:100,cycle:200")
    wb.add_argument("--output", required=True, help="输出项，如 drain:80,evap:20")
    wb.set_defaults(func=cmd_water_balance)

    n = sub.add_parser("noise", help="噪声距离衰减复核")
    n.add_argument("--source", type=float, help="声源源强 dB(A)")
    n.add_argument("--distance", type=float, help="预测点距离 m")
    n.add_argument("--r0", type=float, default=1.0, help="参考距离 m（默认 1）")
    n.add_argument("--ground", type=float, default=0.0, help="地面吸收衰减 dB")
    n.add_argument("--barrier", type=float, default=0.0, help="屏障衰减 dB")
    n.add_argument("--meteo", type=float, default=0.0, help="气象修正 dB")
    n.add_argument("--type", choices=["point", "line"], default="point", help="声源类型")
    n.add_argument("--reported", type=float, help="报告预测值 dB(A)")
    n.add_argument("--tol", type=float, default=1.0, help="允许偏差 dB（默认 1）")
    n.set_defaults(func=cmd_noise)

    ns = sub.add_parser("noise-superpose", help="多声源能量叠加")
    ns.add_argument("levels", help="逗号分隔的声级列表，如 80,80,75,70")
    ns.add_argument("--reported", type=float, help="报告给出的叠加值 dB(A)")
    ns.add_argument("--tol", type=float, default=1.0)
    ns.set_defaults(func=cmd_noise_superpose)

    ef = sub.add_parser("efficiency", help="治理效率一致性验算")
    ef.add_argument("--inlet", type=float, help="进口浓度")
    ef.add_argument("--outlet", type=float, help="出口浓度")
    ef.add_argument("--reported", type=float, help="报告给出的去除效率 %")
    ef.add_argument("--tol", type=float, default=2.0, help="允许偏差 个百分点（默认 2）")
    ef.set_defaults(func=cmd_efficiency)

    q = sub.add_parser("q-value", help="环境风险 Q 值计算")
    q.add_argument("--items", required=True, help="名称:存在量:临界量，逗号分隔")
    q.set_defaults(func=cmd_q_value)

    ta = sub.add_parser("three-accounts", help="改扩建项目三本账勾稽")
    ta.add_argument("--existing", type=float, help="现有工程实际排放量 t/a")
    ta.add_argument("--new", type=float, help="新增项目预测排放量 t/a")
    ta.add_argument("--reduction", type=float, default=None, help="“以新带老”削减量 t/a（默认 0）")
    ta.add_argument("--reported-total", type=float, help="报告给出的全厂排放量 t/a，用于比对")
    ta.add_argument("--tol", type=float, default=5.0, help="允许偏差 %（默认 5）")
    ta.set_defaults(func=cmd_three_accounts)

    sb = sub.add_parser("solvent-balance", help="VOCs 溶剂平衡闭合复核")
    sb.add_argument("--input", required=True, help="投入项，如 溶剂:100")
    sb.add_argument("--output", required=True, help="去向项，如 产品带出:30,回收:20,有组织:5,无组织:8,废活性炭:10")
    sb.set_defaults(func=cmd_solvent_balance)

    args = p.parse_args()
    try:
        return args.func(args)
    except ValueError as exc:
        print(f"[错误] {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
