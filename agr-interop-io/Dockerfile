# agr-interop-io · Adaptador de interoperabilidad (IO1, P4). Python 3.12 + FastAPI.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /srv

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
# El contrato viaja en la imagen: el servicio lo sirve en /interop/v1/openapi.yaml.
COPY openapi ./openapi

RUN useradd --create-home --uid 10001 appuser
USER 10001

EXPOSE 8006
# Sin estado: escala con réplicas (CF1, Hot Spare), no con workers.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8006", "--no-server-header"]
