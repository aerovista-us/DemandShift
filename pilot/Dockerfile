FROM python@sha256:3ed2b2d6f92e4b4fce1ae0ea0e6759f05799626387ec288962e947565ab7d3dc
RUN apk upgrade --no-cache && python -m pip uninstall -y pip
WORKDIR /app
COPY 04_Pilot_App/server.py /app/server.py
COPY 04_Pilot_App/public /app/public
RUN chmod -R a+rX /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER 1000:1000
EXPOSE 8765
CMD ["python","/app/server.py"]
