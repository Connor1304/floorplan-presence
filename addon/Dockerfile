ARG BUILD_FROM
FROM $BUILD_FROM
# Home Assistant builds add-ons from this folder alone, so the app is
# installed from GitHub. This needs the repository to be public.
ARG APP_REF=v0.1.0
RUN apk add --no-cache git \
 && pip install --no-cache-dir "floorplan-presence @ git+https://github.com/Connor1304/floorplan-presence@${APP_REF}"
CMD ["floorplan-presence"]
