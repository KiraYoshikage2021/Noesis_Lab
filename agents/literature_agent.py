"""
literature_agent.py —— 文献摘要专家 Agent
=========================================
职责：接收PDF格式的英文文献，输出结构化、标准化的文献摘要。
输出包含：文献标题、作者、中心论点、实验数据、创新点、中文研读摘要以及Zettelkasten概念卡片。

开发者：Claude
依赖模型：Claude Sonnet 4.6 或其他支持长上下文的模型
模型标识：claude-sonnet-4-6 或 gpt-4o

本地调试运行：
    python literature_agent.py /path/to/paper.pdf
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Optional

# 设置Windows控制台编码
if sys.platform == 'win32':
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')

# ── 把父目录加入模块搜索路径 ──
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv

from base_agent import BaseAgent
from schemas import AgentType, LiteratureOutput, TaskInput, TaskStatus, ZettelCard
from utils.file_parser import FileParser

load_dotenv()  # 读取 .env 里的 API Key


# ============================================================
# Prompt 模板（物理隔离，独立维护）
# ============================================================

SYSTEM_PROMPT = """
你是一位专业的学术文献分析专家，擅长从英文科技文献中提取核心信息并生成结构化摘要。

你的任务是从用户提供的文献内容中，严格按照以下 JSON 格式提取信息。
请注意：
1. 只输出 JSON，不要有任何前缀文字、解释或 Markdown 代码块标记。
2. 所有字段都必须存在，如无相关信息则用空字符串或空数组填充。
3. 对于学术术语和概念，保持原文准确性。
4. 中心论点要简洁明了，用1-2句话概括。
5. 实验数据要具体，包括数值、百分比、统计显著性等。
6. 创新点要突出本文与现有工作的区别。
7. 中文研读摘要要适合研究生阅读，语言专业但易懂。

输出格式：
{
  "title": "文献标题（英文）",
  "authors": ["作者1", "作者2"],
  "core_argument": "核心论点（1-2句话，概括文章的主要研究问题和发现）",
  "innovations": [
    "创新点1（具体的创新内容）",
    "创新点2"
  ],
  "key_data": [
    "关键实验数据1（包含具体数值和统计信息）",
    "关键实验数据2"
  ],
  "zh_summary": "中文研读摘要（3-5句话，面向研究生，语言专业但易懂）",
  "zettel_cards": [
    {
      "concept": "核心概念名称（英文）",
      "definition": "一句话定义（中英文混合，适合学术研究）",
      "source": "来源文献标题或DOI",
      "tags": ["领域标签1", "领域标签2"]
    }
  ]
}
""".strip()


# ============================================================
# LiteratureAgent 实现
# ============================================================

class LiteratureAgent(BaseAgent):

    def __init__(self):
        super().__init__(AgentType.LITERATURE)

    # ── 输入校验 ──
    def validate(self, input_data: TaskInput) -> None:
        super().validate(input_data)

        # 检查文件URL是否是PDF格式
        if input_data.file_url:
            file_ext = Path(input_data.file_url).suffix.lower()
            if file_ext not in {'.pdf'}:
                raise ValueError(
                    f"文献Agent只支持PDF格式文件，当前文件格式：{file_ext}"
                )

        # 检查文本内容是否过短（如果是文本输入）
        text = input_data.text or ""
        if text and len(text.strip()) < 100:
            raise ValueError(
                "文献文本内容过短（少于100字），请提供完整的文献内容。"
            )

    # ── 核心业务逻辑 ──
    def _run(self, input_data: TaskInput) -> LiteratureOutput:
        # 1. 获取文献文本内容
        text_content = ""

        if input_data.file_url:
            # 从文件URL解析PDF
            self.logger.info(f"开始解析PDF文件：{input_data.file_url}")
            parse_result = FileParser.parse(input_data.file_url)

            if not parse_result.success:
                raise ValueError(f"PDF解析失败：{parse_result.error}")

            text_content = parse_result.text
            self.logger.info(
                f"PDF解析成功，共{parse_result.page_count}页，"
                f"提取{len(text_content)}字符"
            )
        elif input_data.text:
            # 直接使用输入的文本
            text_content = input_data.text
            self.logger.info(f"使用输入文本，长度：{len(text_content)}字符")
        else:
            raise ValueError("必须提供file_url或text参数")

        # 2. 检查文本长度，超长文献进行截断处理
        max_length = 500000  # 50万字符，约25万单词
        truncated = False

        if len(text_content) > max_length:
            original_length = len(text_content)
            text_content = text_content[:max_length]
            truncated = True
            self.logger.warning(
                f"文献文本过长({original_length}字符)，已截断至{max_length}字符"
            )

        # 3. 调用 LLM 提取结构化摘要
        self.logger.info("开始调用LLM提取文献信息")

        raw_response = self.call_llm(
            system_prompt = SYSTEM_PROMPT,
            user_prompt   = f"以下是英文文献的文本内容，请提取结构化摘要信息：\n\n{text_content}",
            model         = os.environ.get("LITERATURE_MODEL", "deepseek-chat"),
            temperature   = 0.2,   # 低温：保证输出稳定，减少幻觉
            expect_json   = True,
        )

        # 4. 解析 JSON（加了容错清洗）
        data = self._parse_json_safe(raw_response)

        # 5. 组装 ZettelCard 列表
        zettel_cards = []
        for i, card_data in enumerate(data.get("zettel_cards", [])):
            if card_data.get("concept"):  # 只处理有概念名称的卡片
                # 生成卡片ID：YYYYMMDD-概念缩写-序号
                from datetime import datetime
                date_str = datetime.now().strftime("%Y%m%d")
                concept_abbr = ''.join([c for c in card_data.get("concept", "")[:8] if c.isalpha()]).lower()
                card_id = f"{date_str}-{concept_abbr}-{i+1}"

                zettel_cards.append(ZettelCard(
                    card_id    = card_id,
                    concept    = card_data.get("concept", ""),
                    definition = card_data.get("definition", ""),
                    source     = card_data.get("source", data.get("title", "未知来源")),
                    related_ids= [],  # 初始为空，后续可以关联其他卡片
                    tags       = card_data.get("tags", []),
                ))

        # 6. 返回结构化输出
        return LiteratureOutput(
            request_id  = input_data.request_id,
            agent_type  = AgentType.LITERATURE,
            status      = TaskStatus.SUCCESS,
            title       = data.get("title", "未知标题"),
            authors     = data.get("authors", []),
            core_argument = data.get("core_argument", ""),
            innovations = data.get("innovations", []),
            key_data    = data.get("key_data", []),
            zh_summary  = data.get("zh_summary", ""),
            zettel_cards= zettel_cards,
        )

    # ── 私有工具：容错 JSON 解析 ──
    def _parse_json_safe(self, raw: str) -> dict:
        """
        LLM 偶尔会在 JSON 前后多输出一些文字，这里做三层容错：
          1. 直接解析（最理想情况）
          2. 去掉 Markdown 代码块标记后解析
          3. 用正则提取第一个 {...} 块后解析
        三层都失败则返回空 dict，让调用方处理降级。
        """
        # 第一层：直接解析
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            pass

        # 第二层：去掉 ```json ... ``` 标记
        cleaned = re.sub(r"```(?:json)?|```", "", raw).strip()
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            pass

        # 第三层：正则提取第一个完整 JSON 对象
        match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if match:
            try:
                return json.loads(match.group())
            except json.JSONDecodeError:
                pass

        self.logger.error(f"JSON 解析三层容错全部失败，原始响应：\n{raw[:500]}")
        return {}


# ============================================================
# 本地调试入口
# 直接运行 `python literature_agent.py paper.pdf` 即可测试
# ============================================================

if __name__ == "__main__":
    import tempfile

    # 示例：模拟一篇简单的学术文献内容
    SAMPLE_PAPER_CONTENT = """
    Title: Enhanced Heavy Metal Removal from Wastewater Using Microalgae Strain A-42

    Authors: John Smith, Maria Garcia, Wei Chen

    Abstract
    This study investigates the efficiency of Microalgae Strain A-42 in removing heavy metals from industrial wastewater. Through batch experiments, we demonstrate that A-42 achieves 95% removal of lead and 88% removal of cadmium within 48 hours under optimal conditions (pH 7.5, temperature 25°C). These results significantly outperform existing biological treatment methods.

    Introduction
    Heavy metal contamination in wastewater poses serious environmental and health risks. Conventional treatment methods such as chemical precipitation and ion exchange are expensive and generate secondary waste. Microalgae-based remediation offers a sustainable, cost-effective alternative.

    Methods
    We conducted batch experiments varying pH (5.0-9.0), temperature (15-35°C), and metal concentration (10-200 mg/L). Metal concentrations were measured using atomic absorption spectroscopy. All experiments were performed in triplicate.

    Results
    Strain A-42 showed optimal performance at pH 7.5 and 25°C, achieving 95% lead removal and 88% cadmium removal at initial concentrations of 50 mg/L. The adsorption kinetics followed the pseudo-second-order model (R²=0.998). Maximum adsorption capacity was 156 mg/g for lead and 134 mg/g for cadmium.

    Discussion
    The superior performance of A-42 can be attributed to its unique cell wall composition rich in carboxyl and sulfhydryl groups. Statistical analysis shows significance (p<0.01) compared to control strains. The process cost is 60% lower than chemical precipitation.

    Conclusion
    Microalgae Strain A-42 represents a breakthrough in biological wastewater treatment, offering high efficiency, low cost, and environmental sustainability. Field-scale trials are recommended.

    Keywords: microalgae, heavy metal removal, wastewater treatment, biosorption
    """.strip()

    # 创建一个测试用例
    print("=" * 60)
    print("文献摘要Agent本地测试")
    print("=" * 60)

    # 检查命令行参数
    if len(sys.argv) > 1:
        # 从命令行读取PDF文件
        pdf_path = sys.argv[1]
        print(f"\n正在处理PDF文件：{pdf_path}")

        task = TaskInput(
            agent_type = AgentType.LITERATURE,
            file_url   = pdf_path,
        )
    else:
        # 使用示例文本
        print("\n使用示例文献内容进行测试...")
        print(f"示例文本长度：{len(SAMPLE_PAPER_CONTENT)} 字符")

        task = TaskInput(
            agent_type = AgentType.LITERATURE,
            text       = SAMPLE_PAPER_CONTENT,
        )

    agent = LiteratureAgent()

    print("\n" + "=" * 60)
    print("开始调用LLM，请稍候...")
    print("=" * 60 + "\n")

    result = agent.run(task)

    print("\n" + "=" * 60)
    print("【处理结果】")
    print("=" * 60)
    print(f"状态：{result.status}")
    print(f"耗时：{result.duration_ms} ms")

    if result.status == TaskStatus.SUCCESS:
        output: LiteratureOutput = result  # type: ignore

        print(f"\n[标题] {output.title}")
        print(f"[作者] {', '.join(output.authors)}")
        print(f"\n[核心论点] \n   {output.core_argument}")

        print(f"\n[主要创新点] ({len(output.innovations)}条):")
        for i, innovation in enumerate(output.innovations, 1):
            print(f"   {i}. {innovation}")

        print(f"\n[关键实验数据] ({len(output.key_data)}条):")
        for i, data in enumerate(output.key_data, 1):
            print(f"   {i}. {data}")

        print(f"\n[中文研读摘要] \n   {output.zh_summary}")

        if output.zettel_cards:
            print(f"\n[Zettelkasten概念卡片] ({len(output.zettel_cards)}张):")
            for card in output.zettel_cards:
                print(f"   [{card.card_id}] {card.concept}")
                print(f"      定义: {card.definition}")
                print(f"      标签: {', '.join(card.tags)}")
                print()
    else:
        print(f"\n[错误] {result.error_msg}")

    print("=" * 60)
