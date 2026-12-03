# v2 Lambda image. arm64 (Graviton) to match template.yaml.
FROM --platform=linux/arm64 public.ecr.aws/lambda/python:3.13

COPY infrastructure/v2/requirements.txt ${LAMBDA_TASK_ROOT}/
RUN pip install --no-cache-dir -r ${LAMBDA_TASK_ROOT}/requirements.txt

# Only the modules the v2 job needs; no old notify/dashboard code ships.
# strategy/__init__.py pulls in the old v1 modules, so ship trend_switch.py with an empty package init.
COPY rebalance/__init__.py ${LAMBDA_TASK_ROOT}/rebalance/
COPY rebalance/strategy/trend_switch.py ${LAMBDA_TASK_ROOT}/rebalance/strategy/
RUN touch ${LAMBDA_TASK_ROOT}/rebalance/strategy/__init__.py
COPY rebalance/sync ${LAMBDA_TASK_ROOT}/rebalance/sync/
COPY rebalance/v2 ${LAMBDA_TASK_ROOT}/rebalance/v2/

CMD ["rebalance.v2.handler.handler"]
