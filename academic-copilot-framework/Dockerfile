FROM python:3.11-slim

WORKDIR /app

RUN pip install --no-cache-dir pdfplumber pyyaml

COPY . /app

RUN python -m pip install --no-cache-dir -e .

WORKDIR /app/packages/ade
RUN python -m compiler.cli knowledge build --verify

EXPOSE 8787

CMD ["python", "-m", "compiler.cli", "doctor"]
