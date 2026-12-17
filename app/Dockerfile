FROM python:3.13-slim
WORKDIR /srv
COPY main.py ./main.py
ARG VERSION
COPY ${VERSION}.py orders.py
EXPOSE 8080
CMD ["python", "-u", "main.py"]
