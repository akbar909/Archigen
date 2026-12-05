FROM python:3.11-slim

WORKDIR /app

COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ ./backend
COPY blender/metadata/ ./blender/metadata/
COPY blender/asset-audit.json ./blender/asset-audit.json
COPY images/projects/test_1_single_storey/design.json images/projects/test_1_single_storey/model.glb ./images/projects/test_1_single_storey/
COPY images/projects/test_2_two_storey/design.json images/projects/test_2_two_storey/model.glb ./images/projects/test_2_two_storey/
COPY images/projects/guest_single_storey/design.json images/projects/guest_single_storey/model.glb ./images/projects/guest_single_storey/
COPY images/projects/guest_double_storey/design.json images/projects/guest_double_storey/model.glb ./images/projects/guest_double_storey/

ENV PYTHONUNBUFFERED=1
ENV PORT=7860

WORKDIR /app/backend

CMD ["gunicorn", "app:app"]
