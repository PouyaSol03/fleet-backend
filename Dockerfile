FROM python:3.11-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
WORKDIR /app
# RUN apt-get update && apt-get install -y curl && rm -rf /var/lib/apt/lists/*
# Copy requirements and try to install without build tools
COPY requirements.txt /app/
RUN pip install --no-cache-dir --index-url https://mirror2.chabokan.net/pypi/simple/  -r requirements.txt
# If the above fails, you need build tools
# If it succeeds, you can use this minimal approach
COPY . /app/
# RUN python manage.py migrate
EXPOSE 8836
CMD ["uvicorn", "fleet.asgi:application", "--host", "0.0.0.0", "--port", "8836", "--limit-max-requests", "0", "--timeout-keep-alive", "120"]






