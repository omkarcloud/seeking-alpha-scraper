FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1

COPY requirements.txt .

RUN python -m pip install --no-cache-dir -r requirements.txt

RUN mkdir app
WORKDIR /app
COPY . /app

EXPOSE 8000

# No browser needed: the scraper calls the JSON API Seeking Alpha's own pages use, over plain HTTP.
# Set SEEKING_ALPHA_PROXY to a rotating datacenter proxy for more than a few calls (see config.py).
CMD ["python", "run.py"]
