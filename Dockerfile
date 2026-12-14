FROM php:8.4-apache
ENV VC_DATA_DIR=/data/villa
COPY villacomputer/backend/site/ /var/www/html/
RUN php -r 'exit(extension_loaded("pdo_sqlite") ? 0 : 1);' && a2enmod rewrite && \
    printf '%s\n' 'ServerName localhost' '<Directory /var/www/html>' 'Options -Indexes' 'AllowOverride None' 'RewriteEngine On' 'RewriteRule ^api/ index.php [END]' 'RewriteRule !^(index\.php|api\.php|style\.css)?$ - [F]' '</Directory>' > /etc/apache2/conf-enabled/villa.conf
COPY scripts/start-api.sh /usr/local/bin/start-api
CMD ["sh", "/usr/local/bin/start-api"]
RUN rm -f /etc/apache2/mods-enabled/mpm_event.* /etc/apache2/mods-enabled/mpm_worker.* && apache2ctl configtest
