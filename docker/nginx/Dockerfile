FROM nginx:stable
# Grupo compartido con la aplicación (GID 10001) para leer los documentos privados (0640) vía X-Accel-Redirect.
RUN groupadd --gid 10001 impulso && usermod -aG impulso nginx
