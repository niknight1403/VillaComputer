FROM php:8.4-apache
ENV VC_DATA_DIR=/data/villa
COPY villacomputer/backend/site/ /var/www/html/
ARG RAILWAY_GIT_COMMIT_SHA
RUN set -eu; revision_file=/var/www/html/lib/build-revision.txt; rm -f "$revision_file"; \
    case "${RAILWAY_GIT_COMMIT_SHA:-}" in \
      ''|*[!0-9a-f]*) ;; \
      *) if [ "${#RAILWAY_GIT_COMMIT_SHA}" -eq 40 ]; then \
           umask 022; printf '%s\n' "$RAILWAY_GIT_COMMIT_SHA" > "$revision_file"; \
         fi ;; \
    esac
RUN php -r 'exit(extension_loaded("pdo_sqlite") ? 0 : 1);' && a2enmod rewrite && \
    printf '%s\n' 'ServerName localhost' '<Directory /var/www/html>' 'Options -Indexes' 'AllowOverride None' 'RewriteEngine On' 'RewriteRule ^api/ index.php [END]' 'RewriteRule !^(index\.php|api\.php|style\.css)?$ - [F]' '</Directory>' > /etc/apache2/conf-enabled/villa.conf
COPY scripts/start-api.sh /usr/local/bin/start-api
CMD ["sh", "/usr/local/bin/start-api"]
RUN rm -f /etc/apache2/mods-enabled/mpm_event.* /etc/apache2/mods-enabled/mpm_worker.* && apache2ctl configtest
