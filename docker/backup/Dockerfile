FROM postgres:16
RUN apt-get update && apt-get install -y --no-install-recommends rsync openssh-client && rm -rf /var/lib/apt/lists/*
COPY backup.sh restaurar.sh bucle.sh /usr/local/bin/
RUN chmod +x /usr/local/bin/backup.sh /usr/local/bin/restaurar.sh /usr/local/bin/bucle.sh
ENTRYPOINT ["/usr/local/bin/bucle.sh"]
