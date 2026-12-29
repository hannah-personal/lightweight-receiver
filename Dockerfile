FROM python:3-alpine
COPY receiver.py /receiver.py
USER nobody
EXPOSE 8080
CMD ["python", "-u", "/receiver.py"]