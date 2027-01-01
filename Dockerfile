# Le collecteur (Python de Debian, Chromium pour la connexion) vient de psa_car_controller, épinglé par empreinte : v3.7.10.
ARG BASE=flobz/psa_car_controller@sha256:d3a8b2dc9e970a1a638686b4ba533fae50779fcf22a39ccc3f638a45c86a0f98
FROM ${BASE}

# Les calculs ont leur propre environnement : leurs bibliothèques sont bien plus récentes que celles du collecteur.
COPY requirements.lock /tmp/requirements.lock
RUN python3 -m venv --without-pip /calculs \
 && python3 -m pip --python /calculs/bin/python install --no-cache-dir --only-binary :all: -r /tmp/requirements.lock \
 && useradd --uid 8208 --create-home dashwatt \
 && mkdir -p /donnees && chown dashwatt:dashwatt /donnees && chmod 700 /donnees \
 && chmod a+rx /root && chmod -R a+rX /root/.cache/ms-playwright

COPY . /app
ENV DASHWATT_DONNEES=/donnees DASHWATT_ECOUTE=0.0.0.0 DASHWATT_PORT=8208 TZ=Europe/Paris PYTHONDONTWRITEBYTECODE=1 \
    PLAYWRIGHT_BROWSERS_PATH=/root/.cache/ms-playwright HOME=/home/dashwatt
USER dashwatt
WORKDIR /app
VOLUME /donnees
EXPOSE 8208
HEALTHCHECK --interval=60s --timeout=5s --start-period=30s CMD ["python3", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8208/healthz', timeout=4)"]
ENTRYPOINT ["/calculs/bin/python", "moteur/superviseur.py"]
