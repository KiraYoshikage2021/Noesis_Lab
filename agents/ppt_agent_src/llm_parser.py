import os
import sys
import re
from dotenv import load_dotenv
from openai import OpenAI

# 1. 跨平台路径解析：精准定位各级目录
# 当前目录: agents/ppt_agent_src
current_dir = os.path.dirname(os.path.abspath(__file__))
# 父目录: agents
parent_dir = os.path.dirname(current_dir)
# 根目录: 项目最外层 (包含 .env 和 schemas.py)
project_root = os.path.dirname(parent_dir)

# 2. 动态添加系统路径，彻底解决找不到 schemas 模块的问题
if project_root not in sys.path:
    sys.path.append(project_root)

# 3. 无论在哪运行，都能准确在项目根目录找到 .env 并加载
dotenv_path = os.path.join(project_root, ".env")
load_dotenv(dotenv_path)

# 4. 直接从根目录导入 schemas.py 中的数据模具
from schemas import PresentationSchema

# 初始化客户端
client = OpenAI(
    api_key=os.getenv("DEEPSEEK_API_KEY"),
    base_url="https://api.deepseek.com"
)

def parse_markdown_to_schema(file_path: str) -> PresentationSchema:
    # 读取用户存在本地的 Markdown 笔记
    with open(file_path, "r", encoding="utf-8") as f:
        user_notes = f.read()

    schema_instructions = PresentationSchema.model_json_schema()

    system_prompt = f"""
    你是一位顶级的学术幻灯片设计师。你的任务是阅读用户的原始学习笔记，提炼核心内容，将其重新组织成逻辑严密的幻灯片结构，并输出为指定的 JSON 格式。

    【处理流程】
    1. 提炼核心：过滤掉笔记中的废话，提取关键概念、定理、公式和结论。
    2. 划分框架：自动将内容切分为多页幻灯片。
    3. 智能排版：根据内容智能选择 `layout_type` ("standard_text", "two_column_math", "theorem_proof")。

    【⚠️ 内容生成与语气规范】
    - 绝对不要在幻灯片中包含任何自我介绍。
    - 避免使用“我是”、“我们”等第一人称视角进行叙述，请保持客观严谨的学术语气。

    【⚠️ 核心排版红线：全面拥抱 LaTeX】
    由于最终的幻灯片将由 LaTeX Beamer 渲染，你输出的 `content` 必须完全符合 LaTeX 语法，绝对禁止任何 Markdown 标记！
    - 严禁使用 `#` 号表示标题（在 LaTeX 中是非法的）。
    - 严禁使用 `**加粗**`，如果需要加粗，请严格使用 `\\textbf{{文本}}`。
    - 严禁使用 `-` 或 `*` 表示无序列表，如果需要列点，必须使用以下语法：
      \\begin{{itemize}}
        \\item 第一点
        \\item 第二点
      \\end{{itemize}}
    - 数学与物理公式必须原样保留 LaTeX 语法（如 $...$ 或 $$...$$）。

    【输出规范】
    请严格按照以下 JSON Schema 的结构进行输出：
    {schema_instructions}

    你的最终输出必须是一段完全合法的 JSON 格式文本。请将 JSON 内容包裹在 ```json 和 ``` 之间，不要在代码块外附加任何解释说明。
    """

    print("⏳ 正在请求 DeepSeek-Reasoner (Think) 模型，请耐心等待它对笔记进行深度提炼与重构...")

    response = client.chat.completions.create(
        model="deepseek-reasoner",
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"这是一份原始笔记，请帮我提炼并设计成幻灯片：\n\n{user_notes}"}
        ]
    )

    reply_text = response.choices[0].message.content

    # 提取 JSON
    json_match = re.search(r"```json\s*(.*?)\s*```", reply_text, re.DOTALL)
    if json_match:
        pure_json_str = json_match.group(1)
    else:
        pure_json_str = reply_text.strip()

    # Pydantic 校验
    presentation_data = PresentationSchema.model_validate_json(pure_json_str)

    return presentation_data

# --- 测试区 ---
if __name__ == "__main__":
    # 5. 测试路径：精准指向同目录下的 input.md
    test_file_path = os.path.join(current_dir, "input.md")
    
    try:
        result = parse_markdown_to_schema(test_file_path)
        
        print("\n✅ DeepSeek 解析与 Pydantic 校验成功！")
        print("="*40)
        print(f"🎯 演示文稿主标题提取为: {result.main_title}")
        print(f"👤 作者: {result.author}")
        print(f"📊 包含幻灯片页数: {len(result.slides)} 页")
        print("="*40)
        
    except Exception as e:
        print(f"\n❌ 解析或校验失败，报错信息如下:\n{e}")