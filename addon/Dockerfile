ARG BUILD_FROM
FROM $BUILD_FROM
# Home Assistant builds add-ons from this folder alone, so the app is
# installed from GitHub. This needs the repository to be public.
ARG APP_REF=main
# Using BUILD_VERSION in the install step makes Docker reinstall the app on
# every new add-on version instead of reusing the cached old install.
ARG BUILD_VERSION
ENV FP_PORT=8099
RUN apk add --no-cache git \
 && echo "Installing Floorplan Presence ${BUILD_VERSION} from ${APP_REF}" \
 && pip install --no-cache-dir "floorplan-presence @ git+https://github.com/Connor1304/floorplan-presence@${APP_REF}"
CMD ["floorplan-presence"]
