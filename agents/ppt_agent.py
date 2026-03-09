import os
import sys
import subprocess
from jinja2 import Environment, FileSystemLoader

# --- 解决跨目录/跨文件引用的终极方案 ---
# 1. 获取当前文件 (ppt_agent.py) 所在的 agents 目录
current_dir = os.path.dirname(os.path.abspath(__file__))
# 2. 获取项目的根目录 (即外层的 AI-BEAMER-AGENT 目录)
project_root = os.path.dirname(current_dir)

# 3. 将根目录和当前目录加入系统环境变量，确保能随意跨文件夹导包
if project_root not in sys.path:
    sys.path.append(project_root)
if current_dir not in sys.path:
    sys.path.append(current_dir)

# 导入同级目录 ppt_agent_src 下的解析器函数
from ppt_agent_src.llm_parser import parse_markdown_to_schema

def write_content_to_md(content: str):
    """
    【新增功能】将传入的字符串直接写入到 input.md 文件中
    """
    input_file = os.path.join(current_dir, "ppt_agent_src", "input.md")
    os.makedirs(os.path.dirname(input_file), exist_ok=True)
    
    with open(input_file, "w", encoding="utf-8") as f:
        f.write(content)
    print(f"📝 成功将最新笔记内容写入到: {input_file}")

def render_to_tex(schema_obj, output_tex_path):
    """
    负责将 Pydantic 数据对象填入 Jinja2 模板，并生成 .tex 文件
    """
    templates_dir = os.path.join(current_dir, 'ppt_agent_src', 'templates')

    env = Environment(
        loader=FileSystemLoader(templates_dir),
        block_start_string='<%',
        block_end_string='%>',
        variable_start_string='<<',
        variable_end_string='>>'
    )

    template = env.get_template('metropolis.tex')
    output_text = template.render(**schema_obj.model_dump())

    with open(output_tex_path, "w", encoding="utf-8") as f:
        f.write(output_text)

def compile_tex_to_pdf(tex_path):
    """
    负责在后台静默调用系统 xelatex 引擎编译 PDF，并打扫战场
    """
    build_dir = os.path.dirname(os.path.abspath(tex_path))
    tex_filename = os.path.basename(tex_path)

    try:
        subprocess.run(
            ["xelatex", "-interaction=nonstopmode", tex_filename],
            cwd=build_dir,
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )
    except FileNotFoundError:
        print("❌ 找不到 xelatex 命令！Windows 用户请确保已安装 MiKTeX 并将其添加到了系统环境变量 (PATH) 中。")
        return
    except subprocess.CalledProcessError:
        print("❌ 物理编译失败，请检查输入笔记中是否有非法的 LaTeX 特殊字符。")
        return

    extensions_to_remove = ['.aux', '.log', '.nav', '.out', '.snm', '.toc', '.vrb']
    base_name = os.path.splitext(tex_filename)[0]
    
    for ext in extensions_to_remove:
        temp_file = os.path.join(build_dir, f"{base_name}{ext}")
        if os.path.exists(temp_file):
            os.remove(temp_file)

if __name__ == "__main__":
    # 使用安全的绝对路径拼接
    input_file = os.path.join(current_dir, "ppt_agent_src", "input.md")
    build_dir = os.path.join(current_dir, "ppt_agent_src", "build")
    output_tex = os.path.join(build_dir, "presentation.tex")

    os.makedirs(build_dir, exist_ok=True)

    if not os.path.exists(input_file):
        print(f"❌ 找不到输入文件，请先创建：{input_file}")
        exit(1)

    print("\n🚀 正在呼叫 DeepSeek 解析笔记...")
    try:
        schema_data = parse_markdown_to_schema(input_file)
    except Exception as e:
        print(f"❌ 解析失败: {e}")
        exit(1)

    print("🎨 正在生成 LaTeX 源码...")
    render_to_tex(schema_data, output_tex)

    print("🔨 正在调用 xelatex 编译 PDF (请稍候几秒)...")
    compile_tex_to_pdf(output_tex)

    print(f"✅ 恭喜！幻灯片生成完毕！请在 {build_dir} 文件夹中查看 presentation.pdf\n")