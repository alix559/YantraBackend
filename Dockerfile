# MaterialGrammar's pixi lock provides linux-64, not linux-aarch64.
# On Apple Silicon, build and run this image as linux/amd64.
FROM --platform=linux/amd64 python:3.13-bookworm

RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential ca-certificates curl git \
    && rm -rf /var/lib/apt/lists/*

RUN curl -fsSL https://pixi.sh/install.sh | PIXI_HOME=/usr/local/pixi bash
ENV PATH="/usr/local/pixi/bin:${PATH}"

# Clone once at image build. Kernel starts do not download or compile this again.
ARG MG_REPO=https://github.com/alix559/MaterialGrammar.git
ARG MG_REF=main
RUN git clone --depth 1 --branch "${MG_REF}" "${MG_REPO}" /opt/MaterialGrammar \
    && cd /opt/MaterialGrammar \
    && pixi install --locked \
    && pixi run install-py

ENV MATERIAL_GRAMMAR_PYTHON=/opt/MaterialGrammar/.pixi/envs/default/bin/python

WORKDIR /opt/YantraBackend
COPY . .
RUN pip install --no-cache-dir -e ./yantrabackend 'ipykernel>=6'

WORKDIR /opt/YantraBackend/yantrabackend/yantrabackend
EXPOSE 5002
CMD ["python", "conversation.py"]
