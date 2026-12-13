FROM caddy:2.11.9 AS caddy_source

FROM python:3.12-slim
RUN python -m pip install --no-cache-dir --index-url https://pypi.org/simple ansible-core==2.20.11 \
    && useradd --create-home --uid 10001 --user-group lab \
    && mkdir -p /lab/runtime
COPY --from=caddy_source /usr/bin/caddy /opt/lab/caddy
WORKDIR /lab
COPY ansible.cfg file_crud.yml caddy_deploy.yml verify.py ./
COPY inventory/ inventory/
COPY roles/ roles/
USER 10001:10001
