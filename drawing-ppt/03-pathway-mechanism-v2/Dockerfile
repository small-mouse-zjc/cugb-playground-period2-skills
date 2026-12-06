# 干净环境：Debian slim + poppler（PNG/文本抽取）+ 可被 reportlab 嵌入的 TrueType CJK 字体
FROM python:3.11-slim

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MPLBACKEND=Agg

RUN apt-get update && apt-get install -y --no-install-recommends \
        poppler-utils \
        fonts-noto-core \
        fonts-droid-fallback \
        fonts-wqy-zenhei \
        ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt

COPY . /app

# 构建期冒烟测试：示例案例必须能出 PDF/SVG/PNG，且自检全通过
RUN python src/reproduce.py --case examples/demo_case --out /tmp/smoke \
        --trace /tmp/smoke/trace.jsonl --quiet \
    && test -s /tmp/smoke/figure.pdf \
    && test -s /tmp/smoke/figure.svg \
    && test -s /tmp/smoke/figure.png \
    && python -c "import json;d=json.load(open('/tmp/smoke/result.json'));assert d['validation']['summary']['fail']==0,(d['validation'])"

# 运行期：/input 挂载案例，/app/work 放 model.json，结果写 /app/output
RUN mkdir -p /app/work /app/output
CMD ["python", "src/reproduce.py", \
     "--case", "/input/case.json", \
     "--model", "/app/work/model.json", \
     "--out", "/app/output", \
     "--trace", "/app/work/trace.jsonl"]
