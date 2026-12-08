# Works on Hugging Face Spaces (Docker SDK), Render, Koyeb, Tencent Cloud Lighthouse/CVM or any Docker host.
FROM python:3.12-slim
# Hugging Face Spaces runs containers as user 1000
RUN useradd -m -u 1000 user
USER user
ENV PATH="/home/user/.local/bin:$PATH" PYTHONUNBUFFERED=1 PORT=8000
WORKDIR /home/user/app
COPY --chown=user requirements.txt .
RUN pip install --no-cache-dir --user -r requirements.txt
COPY --chown=user . .
# Retrain inside the image so the saved model matches this scikit-learn version (about 30 s).
RUN python -m clearlane.model
EXPOSE 8000
CMD ["python", "-m", "clearlane.server"]
