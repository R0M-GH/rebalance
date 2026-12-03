# Lambda container image (pandas/yfinance too large for zip deployment).
# arm64: native build on Apple Silicon / ARM WSL (matches template Architectures).
# For x86-only hosts, use: FROM --platform=linux/amd64 public.ecr.aws/lambda/python:3.12
#   and set Architectures: [x86_64] in template.yaml.
FROM --platform=linux/arm64 public.ecr.aws/lambda/python:3.12

COPY requirements-lambda.txt ${LAMBDA_TASK_ROOT}/
RUN pip install --no-cache-dir -r ${LAMBDA_TASK_ROOT}/requirements-lambda.txt

COPY rebalance ${LAMBDA_TASK_ROOT}/rebalance/

CMD ["rebalance.lambda_handler.handler"]
