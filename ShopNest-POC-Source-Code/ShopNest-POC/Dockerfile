FROM python:3.13-slim
WORKDIR /app
RUN pip install --no-cache-dir 'psycopg[binary]==3.2.10' pika==1.3.2
COPY shopnest.py schema.sql ./
COPY domain/*.py domain/
USER 10001
CMD ["python","-B","-u","shopnest.py","serve"]
