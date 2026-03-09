import os
import sys
from jinja2 import Environment, FileSystemLoader

# 1. 跨平台路径解析：精准定位各级目录
# 当前目录: agents/ppt_agent_src
current_dir = os.path.dirname(os.path.abspath(__file__))
# 父目录: agents
parent_dir = os.path.dirname(current_dir)
# 根目录: 项目最外层 (包含 schemas.py)
project_root = os.path.dirname(parent_dir)

# 2. 动态添加系统路径，彻底解决找不到 schemas 模块的问题
if project_root not in sys.path:
    sys.path.append(project_root)

# 3. 直接从根目录导入 schemas.py 中的数据模具
from schemas import PresentationSchema, SlideSchema

def run_render():
    # 4. 配置 Jinja2 环境，使用绝对路径加载 templates 文件夹
    templates_dir = os.path.join(current_dir, 'templates')
    env = Environment(
        loader=FileSystemLoader(templates_dir),
        block_start_string='<%',
        block_end_string='%>',
        variable_start_string='<<',
        variable_end_string='>>'
    )

    # 5. 准备“假数据”（模拟将来 AI 生成的内容）
    test_data = PresentationSchema(
        main_title="AI 与高能物理的碰撞",
        author="Zou Yihui",
        slides=[
            SlideSchema(
                layout_type="standard_text",
                title="什么是 ai-beamer-agent?",
                content="这是一个基于 Python 的自动化工具，旨在将 AI 生成的逻辑直接转化为精美的 LaTeX 幻灯片。"
            ),
            # 注意看 content= 后面的那个 r
            SlideSchema(
                layout_type="two_column_math",
                title="物理公式示例",
                # 使用 r""" """ 可以让你直接在代码里换行，且完美兼容 LaTeX 公式
                content=r"""我们可以在这里轻松排版拉格朗日量：

$\mathcal{L} = \bar{\psi}(i\gamma^\mu D_\mu - m)\psi$""" 
            )
        ]
    )

    # 6. 加载模板并渲染
    template = env.get_template('default_beamer.tex')
    output_text = template.render(**test_data.model_dump())

    # 7. 将结果写入 build 文件夹
    build_dir = os.path.join(current_dir, 'build')
    os.makedirs(build_dir, exist_ok=True)
    output_file = os.path.join(build_dir, "output_test.tex")
    
    with open(output_file, "w", encoding="utf-8") as f:
        f.write(output_text)

    print(f"🚀 Jinja2 渲染测试成功！已生成 {output_file}")

if __name__ == "__main__":
    run_render()