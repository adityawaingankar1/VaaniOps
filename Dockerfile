FROM python:3.14-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
WORKDIR /srv/app
ENV PYTHONUNBUFFERED=1
CMD ["python", "start.py"]
