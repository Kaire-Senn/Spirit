#!/usr/bin/env python3
"""环评报告快速诊断扫描——8轮信号扫描，定位问题高发区后定向精读。

Usage:
    python diagnostic_scan.py <text_file>                    # 单文件扫描
    python diagnostic_scan.py <text_file> --json              # JSON 输出（供程序消费）
    python diagnostic_scan.py <text_file> --eco               # 生态影响类模式（含第二轮生态信号）

在 eia-review 工作流的 execute_code 中使用：
    from hermes_tools import terminal
    result = terminal(f"python {skill_dir}/scripts/diagnostic_scan.py <text_file>")
    print(result["output"])

扫描覆盖8+1轮：
  1. 标准/导则引用完整性（GB 3095, HJ 2.2, HJ 19 等15项）
  2. 生态类专用信号（样方、样线、生态流量等19项，--eco 模式启用）
  3. 评价等级关键词（评价工作等级、风险潜势、水污染/水文要素影响型等）
  4. 关键数据/版本信号（总氮、劣Ⅴ、GB3095旧版、Pmax、安全余量、三线一单等）
  5. 章节标题完整性（报告表6/7章标准标题，根据报告类型判定）
  6. 占位符/模板检测（…………、******、……市……镇……）
  6.5 专项评价"有壳无肉"检测（声明了专项但无预测内容）
  7. 结论与数据矛盾检测（监测标"劣Ⅴ"但结论声称"满足标准"、声功能区矛盾）
  7.5 敏感区"有图无文"检测（附图含风景名胜区/自然保护区图但正文无实质性分析）
"""

import sys
import re
import json
from pathlib import Path


def scan_report(text: str, eco_mode: bool = False) -> dict:
    """对报告全文执行7轮信号扫描，返回结构化结果。"""
    results = {"rounds": {}, "critical_flags": []}

    # 第一轮：标准/导则引用完整性
    r1_items = [
        ("GB 3095", "环境空气质量标准"),
        ("HJ 2.4", "声环境导则"),
        ("HJ 19", "生态影响导则"),
        ("HJ 169", "环境风险导则"),
        ("HJ 610", "地下水导则"),
        ("HJ 964", "土壤导则"),
        ("HJ 2.1", "总纲"),
        ("HJ 2.2", "大气导则"),
        ("HJ 2.3", "地表水导则"),
        ("GB 3838", "地表水环境质量标准(有空格)"),
        ("GB3838", "地表水环境质量标准(无空格)"),
        ("GB 3096", "声环境质量标准(有空格)"),
        ("GB3096", "声环境质量标准(无空格)"),
    ]
    r1 = []
    for kw, label in r1_items:
        count = text.count(kw)
        r1.append({"keyword": kw, "label": label, "count": count, "hit": count > 0})
    results["rounds"]["1_standards"] = r1

    # 第二轮：生态类专用信号
    r2_items = [
        ("样方", "植被样方调查"), ("样线", "动物样线调查"),
        ("生态流量", "生态流量保障"), ("生态调度", "生态调度方案"),
        ("过鱼", "过鱼设施"), ("累积影响", "累积影响分析"),
        ("跟踪监测", "跟踪监测计划"), ("生态监测", "生态监测"),
        ("避让", "避让优先"), ("减缓", "减缓措施"),
        ("修复", "生态修复"), ("补偿", "生态补偿"),
        ("生物量", "生物量量化"), ("野生动物", "野生动物"),
        ("栖息地", "栖息地"), ("浮游植物", "浮游植物调查"),
        ("浮游动物", "浮游动物调查"), ("底栖动物", "底栖动物调查"),
        ("鱼类", "鱼类调查"), ("乡土", "乡土物种"),
    ]
    r2 = []
    for kw, label in r2_items:
        count = text.count(kw)
        r2.append({"keyword": kw, "label": label, "count": count, "hit": count > 0})
    results["rounds"]["2_ecological"] = r2

    # 第三轮：评价等级关键词
    r3_items = [
        ("评价工作等级", "评价工作等级"),
        ("一级评价", "一级评价"),
        ("二级评价", "二级评价"),
        ("风险潜势", "风险潜势判定"),
        ("Q值", "Q值计算"),
        ("水污染影响型", "水污染影响型判定"),
        ("水文要素影响型", "水文要素影响型判定"),
    ]
    r3 = []
    for kw, label in r3_items:
        count = text.count(kw)
        r3.append({"keyword": kw, "label": label, "count": count, "hit": count > 0})
    results["rounds"]["3_grading"] = r3

    # 第四轮：关键数据/版本信号（含行号定位）
    r4_items = [
        ("总氮", "总氮监测数据"), ("劣Ⅴ", "劣Ⅴ类水质"),
        ("GB3095-2012", "旧版大气标准(无空格)"), ("GB 3095-2012", "旧版大气标准(有空格)"),
        ("GB 3095-2026", "新版大气标准"), ("安全余量", "安全余量"),
        ("Pmax", "大气评价等级Pmax"), ("D10%", "大气评价范围D10%"),
        ("比选", "方案比选"), ("选址选线", "选址选线"),
        ("生态保护红线", "生态保护红线"), ("三线一单", "三线一单"),
        ("Q值", "风险Q值"), ("危废", "危险废物"),
        ("GB 18597", "危废贮存标准"), ("GB1252 3", "GB12523编号格式错误(空格)"),
        ("GB12523-2025", "GB12523-2025(现行)"), ("GB 12523-2025", "GB12523-2025(现行-有空格)"),
        ("GB12523-2011", "GB12523-2011(已废止!)"), ("GB 12523-2011", "GB12523-2011(已废止!有空格)"),
        ("GB34330-2025", "GB34330-2025(现行)"), ("GB 34330-2025", "GB34330-2025(现行-有空格)"),
        ("GB34330-2017", "GB34330-2017(已废止!)"), ("GB 34330-2017", "GB34330-2017(已废止!有空格)"),
    ]
    r4 = []
    for kw, label in r4_items:
        count = text.count(kw)
        entry = {"keyword": kw, "label": label, "count": count, "hit": count > 0}
        if count > 0:
            entry["first_line"] = text[: text.find(kw)].count("\n") + 1
        r4.append(entry)
    results["rounds"]["4_data_signals"] = r4

    # 第五轮：章节标题完整性（覆盖污染影响类6章+生态影响类7章）
    r5_items = [
        "一、建设项目基本情况",
        "二、建设项目工程分析",      # 污染影响类
        "二、建设内容",              # 生态影响类
        "三、区域环境质量现状",      # 污染影响类
        "三、生态环境现状",          # 生态影响类
        "四、主要环境影响和保护措施",  # 污染影响类
        "四、生态环境影响分析",      # 生态影响类
        "五、环境保护措施监督检查清单", # 污染影响类
        "五、主要生态环境保护措施",   # 生态影响类
        "六、结论",                  # 污染影响类
        "六、生态环境保护措施监督检查清单", # 生态影响类
        "七、结论",                  # 生态影响类
        "比选方案", "选址选线",
    ]
    r5 = []
    for kw in r5_items:
        r5.append({"label": kw, "present": kw in text})
    results["rounds"]["5_sections"] = r5

    # 第六轮：占位符/模板检测
    r6_items = ["…………", "******", "……市……镇……"]
    r6 = []
    for filler in r6_items:
        if filler in text:
            r6.append({"filler": filler, "found": True})
    
    # 第六轮扩展：模板残留检测（行业/工艺名误植）
    r6x_items = [
        ("制版车间", "模板残留-制版车间（非本项目工艺）"),
        ("制版", "模板残留-制版相关词汇（可能为印刷/制版项目模板残留）"),
        ("注：黄色虚线部分为本次扩建内容", "模板残留-扩建标注（项目为新建但出现扩建图注）"),
        ("注：黄色虚线部分为本次扩建", "模板残留-扩建标注"),
    ]
    for kw, label in r6x_items:
        if kw in text:
            r6.append({"filler": kw, "found": True, "detail": label})
    
    # 第六轮扩展2：内部批注/编制讨论检测
    # 模式：短行以"？"结尾 + 不含正式报告用语
    # 修复：原文件从转义环境复制而来，\\n/\\d/\\S/\\? 均为双重转义（匹配字面反斜杠），
    # 导致按行分割失效、内部批注检测不工作。已改回标准正则。
    internal_comment_patterns = [
        (r'^[^。]{2,40}[?？]$', "疑似内部批注-短问句"),
        (r'建议\d{1,3}$', "疑似内部批注-'建议N'格式"),
        (r'注明\S+$', "疑似内部批注-'注明X'任务备忘"),
    ]
    for line in text.split("\n"):
        line = line.strip()
        for pat, label in internal_comment_patterns:
            if re.match(pat, line) and len(line) < 50:
                if not any(kw in line for kw in ["标准", "排放", "监测", "评价"]):
                    r6.append({"filler": line, "found": True, "detail": f"{label}: '{line}'"})
                    break
    
    results["rounds"]["6_placeholders"] = r6

    # 第6.5轮：专项评价"有壳无肉"检测
    # 检查是否声明了专项评价但缺少关键预测内容
    r65 = []
    # 大气专项：声明了"有"但无Pmax/AERSCREEN/评价等级
    has_atmo_special = re.search(r'大气.*?专[项].*?评[价价].*?有|大气.*?设[置].*?专[项]', text)
    has_atmo_content = any(kw in text for kw in ['Pmax', 'AERSCREEN', '估算模式', '评价工作等级', '评价等级'])
    if has_atmo_special and not has_atmo_content:
        r65.append({"type": "大气专项有壳无肉", "detail": "声明了大气专项评价但未发现Pmax/AERSCREEN/评价等级等核心预测内容"})
        results["critical_flags"].append("大气专项评价声明'有'但缺少预测内容（Pmax/AERSCREEN/评价等级）")
    # 风险专项：声明了"有"但无Q值/风险潜势
    has_risk_special = re.search(r'环境风险.*?专[项].*?评[价价].*?有|风险.*?设[置].*?专[项]', text)
    has_risk_content = any(kw in text for kw in ['风险潜势', 'Q值', 'Q值', '最大可信事故'])
    if has_risk_special and not has_risk_content:
        r65.append({"type": "风险专项有壳无肉", "detail": "声明了风险专项评价但未发现Q值/风险潜势/最大可信事故等核心内容"})
        results["critical_flags"].append("风险专项评价声明'有'但缺少核心内容（Q值/风险潜势/最大可信事故）")
    results["rounds"]["6.5_special_assessment_hollow"] = r65

    # 第7.5轮：敏感区"有图无文"检测
    # 检测附图中出现了敏感区图件但正文缺乏对应分析的模式
    r75 = []
    sensitive_area_map_signals = [
        ("风景名胜区", "风景名胜区总体规划图"),
        ("自然保护区", "自然保护区"),
        ("生态保护红线", "生态保护红线"),
        ("饮用水水源", "饮用水水源保护区"),
    ]
    for kw_area, kw_map in sensitive_area_map_signals:
        # 在TOC/附图部分提到该敏感区
        toc_hit = kw_map in text[: text.find("一、建设项目基本情况")] if "一、建设项目基本情况" in text else kw_map in text[:2000]
        # 但正文（TOC之后）中缺乏实质性分析关键词
        body_start = text.find("一、建设项目基本情况")
        if body_start < 0:
            body_start = 2000
        body = text[body_start:]
        # 实质性分析信号：距离、外围保护地带、条例、符合性、位置关系等
        analysis_signals = ["距离", "外围保护地带", "条例", "符合性分析", "位置关系", "m", "km", "公里", "米"]
        has_map = kw_map in text[:body_start] if body_start > 0 else False
        has_analysis = kw_area in body and any(s in body[body.find(kw_area):body.find(kw_area)+1500] if kw_area in body else False for s in analysis_signals)
        if has_map and not has_analysis:
            r75.append({"type": f"{kw_area}有图无文",
                        "detail": f"附图中存在{kw_map}但正文（基本情况/规划符合性章节）中缺乏距离、位置关系、合规性条款等实质性分析"})
            results["critical_flags"].append(f"敏感区「{kw_area}」附图存在但正文缺乏实质性分析（有图无文）")
    results["rounds"]["7.5_sensitive_area_hollow"] = r75

    # 第七轮：结论与数据矛盾检测
    contradictions = []
    if "劣Ⅴ" in text and any(kw in text for kw in ["满足Ⅴ类标准", "满足Ⅴ类", "可满足", "满足标准"]):
        positions = []
        for m in re.finditer(r"劣Ⅴ", text):
            line_num = text[: m.start()].count("\n") + 1
            positions.append(f"  监测数据'劣Ⅴ'出现在第{line_num}行")
        for kw in ["满足Ⅴ类标准", "满足Ⅴ类", "可满足"]:
            for m in re.finditer(kw, text):
                line_num = text[: m.start()].count("\n") + 1
                positions.append(f"  结论声称'{kw}'出现在第{line_num}行")
        contradictions.append({"type": "劣Ⅴ矛盾", "detail": "监测标注'劣Ⅴ'但结论声称'满足Ⅴ类标准'",
                                "positions": positions})
        results["critical_flags"].append("监测数据与结论矛盾：监测标'劣Ⅴ'但结论声称达标")

    # 声功能区矛盾检测
    if "3类" in text and "1类" in text and any(kw in text for kw in ["下金山", "居民", "村庄", "敏感点"]):
        contradictions.append({"type": "声功能区矛盾",
                               "detail": "项目区自称3类但敏感点附近有1类区——须核实评价等级是否按较高等级判定"})
        results["critical_flags"].append("声功能区可能矛盾：项目3类区但敏感点有1类区")

    results["rounds"]["7_contradictions"] = contradictions

    # 汇总快速判断
    if r6:
        results["critical_flags"].append(f"发现占位符{', '.join(i['filler'] for i in r6)} ——可能是模板/半成品")

    return results


def format_output(results: dict, eco_mode: bool = False) -> str:
    """将扫描结果格式化为可读文本输出。"""
    lines = []
    lines.append("=" * 60)
    lines.append("环评报告快速诊断扫描结果")
    lines.append("=" * 60)

    # 第一轮
    lines.append("\n【第一轮】标准/导则引用完整性")
    lines.append("-" * 40)
    for item in results["rounds"]["1_standards"]:
        mark = "✓" if item["hit"] else "✗"
        lines.append(f"  [{mark}] {item['label']}: {item['count']}次")

    # 第二轮（仅生态模式）
    if eco_mode:
        lines.append("\n【第二轮】生态类专用信号")
        lines.append("-" * 40)
        for item in results["rounds"]["2_ecological"]:
            mark = "✓" if item["hit"] else "✗"
            lines.append(f"  [{mark}] {item['label']}: {item['count']}次")

    # 第三轮
    lines.append("\n【第三轮】评价等级关键词")
    lines.append("-" * 40)
    for item in results["rounds"]["3_grading"]:
        mark = "✓" if item["hit"] else "✗"
        lines.append(f"  [{mark}] {item['label']}: {item['count']}次")

    # 第四轮
    lines.append("\n【第四轮】关键数据/版本信号")
    lines.append("-" * 40)
    for item in results["rounds"]["4_data_signals"]:
        if item["count"] > 0:
            lines.append(f"  [!] {item['label']}: {item['count']}次, 首次出现在第{item['first_line']}行")
        else:
            lines.append(f"  [ ] {item['label']}: 未出现")

    # 第五轮
    lines.append("\n【第五轮】章节标题完整性")
    lines.append("-" * 40)
    for item in results["rounds"]["5_sections"]:
        mark = "✓" if item["present"] else "✗"
        lines.append(f"  [{mark}] {item['label']}")

    # 第六轮
    lines.append("\n【第六轮】占位符/模板检测")
    lines.append("\n【第六轮】占位符/模板检测")
    lines.append("-" * 40)
    if results["rounds"]["6_placeholders"]:
        for item in results["rounds"]["6_placeholders"]:
            lines.append(f"  [⚠] 发现占位符 '{item['filler']}'——可能是模板/半成品")
    else:
        lines.append("  [✓] 无占位符")

    # 第6.5轮
    lines.append("\n【第6.5轮】专项评价\"有壳无肉\"检测")
    lines.append("-" * 40)
    if results["rounds"].get("6.5_special_assessment_hollow"):
        for item in results["rounds"]["6.5_special_assessment_hollow"]:
            lines.append(f"  [⚠] {item['detail']}")
    else:
        lines.append("  [✓] 未发现专项评价\"有壳无肉\"问题")

    # 第7.5轮
    lines.append("\n【第7.5轮】敏感区\"有图无文\"检测")
    lines.append("-" * 40)
    if results["rounds"].get("7.5_sensitive_area_hollow"):
        for item in results["rounds"]["7.5_sensitive_area_hollow"]:
            lines.append(f"  [⚠] {item['detail']}")
    else:
        lines.append("  [✓] 未发现敏感区\"有图无文\"问题")

    # 第七轮
    lines.append("\n【第七轮】结论与数据矛盾检测")
    lines.append("-" * 40)
    if results["rounds"]["7_contradictions"]:
        for item in results["rounds"]["7_contradictions"]:
            lines.append(f"  [⚠] {item['detail']}")
            for pos in item.get("positions", []):
                lines.append(pos)
    else:
        lines.append("  [✓] 未发现明显矛盾")

    # 关键标记
    if results["critical_flags"]:
        lines.append("\n" + "=" * 60)
        lines.append("⚠ 关键发现")
        lines.append("=" * 60)
        for flag in results["critical_flags"]:
            lines.append(f"  • {flag}")

    lines.append("")
    return "\n".join(lines)


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        print(__doc__)
        sys.exit(0)

    filepath = sys.argv[1]
    output_json = "--json" in sys.argv
    eco_mode = "--eco" in sys.argv or True  # 默认启用生态扫描

    text = Path(filepath).read_text(encoding="utf-8")
    results = scan_report(text, eco_mode=eco_mode)

    if output_json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        print(format_output(results, eco_mode=eco_mode))


if __name__ == "__main__":
    main()
