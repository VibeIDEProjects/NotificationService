# syntax=docker/dockerfile:1.7

# ─── Stage 1: Composer dependencies ───────────────────────────────
FROM composer:2.7 AS vendor

WORKDIR /app

COPY composer.json composer.lock* ./
RUN --mount=type=cache,target=/root/.composer/cache \
    composer install --no-dev --no-scripts --no-autoloader --prefer-dist

COPY . .
RUN --mount=type=cache,target=/root/.composer/cache \
    composer dump-autoload --optimize --no-dev

# ─── Stage 2: PHP-FPM runtime ────────────────────────────────────
FROM php:8.3-fpm-alpine AS runtime

RUN apk add --no-cache \
    nginx \
    supervisor \
    bash \
    curl \
    icu-dev \
    libpq-dev \
    oniguruma-dev \
    $PHPIZE_DEPS \
 && docker-php-ext-install pdo pdo_pgsql bcmath intl opcache \
 && pecl install redis \
 && docker-php-ext-enable redis \
 && apk del $PHPIZE_DEPS

WORKDIR /var/www

COPY --from=vendor /app /var/www

RUN chown -R www-data:www-data /var/www \
 && chmod -R 755 /var/www/storage /var/www/bootstrap/cache

RUN { \
    echo 'memory_limit=256M'; \
    echo 'upload_max_filesize=10M'; \
    echo 'post_max_size=10M'; \
    echo 'date.timezone=UTC'; \
    echo 'opcache.enable=1'; \
    echo 'opcache.validate_timestamps=0'; \
    echo 'opcache.max_accelerated_files=20000'; \
} > /usr/local/etc/php/conf.d/zz-app.ini

EXPOSE 8080

CMD ["php-fpm", "-F"]
