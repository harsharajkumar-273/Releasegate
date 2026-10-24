# Explicitly defective synthetic drill image. Never deploy to the public service.
FROM python:3.12-slim
WORKDIR /workspace
COPY app app
COPY web web
COPY evidence evidence
COPY fixtures/defective_checkout.py app/checkout.py
RUN mkdir -p /workspace/artifacts && chown 65532:65532 /workspace/artifacts
USER 65532:65532
ENV HOST=0.0.0.0 PORT=8080 ALLOW_DEMO_RELEASES=0 RECOVERY_MODE=production
EXPOSE 8080
CMD ["python", "-m", "app.server"]
