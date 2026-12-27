"""Thin helpers around the AWS services shared by the three Lambdas."""
import functools
import json
import os

import boto3
from botocore.config import Config


@functools.lru_cache(maxsize=None)
def client(service):
    return boto3.client(service, config=Config(
        retries={"mode": "standard", "max_attempts": 5}, max_pool_connections=20))


def read_json(key):
    response = client("s3").get_object(Bucket=os.environ["DATA_BUCKET"], Key=key)
    return json.loads(response["Body"].read())


def write_text(key, text, content_type):
    client("s3").put_object(
        Bucket=os.environ["DATA_BUCKET"], Key=key, Body=text.encode("utf-8"), ContentType=content_type
    )


def write_json(key, value):
    write_text(key, json.dumps(value, ensure_ascii=False), "application/json")


def list_ids(prefix):
    """Return the item ids stored as `<prefix><id>.json`."""
    ids, token = set(), None
    while True:
        extra = {"ContinuationToken": token} if token else {}
        page = client("s3").list_objects_v2(Bucket=os.environ["DATA_BUCKET"], Prefix=prefix, **extra)
        ids.update(o["Key"][len(prefix):].removesuffix(".json") for o in page.get("Contents", []))
        token = page.get("NextContinuationToken")
        if not token:
            return ids


def index_args():
    return {"vectorBucketName": os.environ["VECTOR_BUCKET"], "indexName": os.environ["VECTOR_INDEX"]}


def embed(text):
    response = client("bedrock-runtime").invoke_model(
        modelId=os.environ["EMBEDDING_MODEL_ID"],
        body=json.dumps(
            {"inputText": text, "dimensions": int(os.environ["EMBEDDING_DIMENSION"]), "normalize": True}
        ),
    )
    return json.loads(response["body"].read())["embedding"]


def ask_json(model_id, instructions, content, schema, effort, max_tokens):
    """Ask a model for JSON matching `schema`. The model has no tools, so instructions hidden
    in `content` have nothing to act on. `max_tokens` includes the model's thinking. Keep it tight:
    some models fill JSON answers with blank space until they reach it."""
    response = client("bedrock-runtime").converse(
        modelId=model_id,
        system=[{"text": instructions}],
        messages=[{"role": "user", "content": [{"text": content}]}],
        inferenceConfig={"maxTokens": max_tokens},
        outputConfig={
            **({"effort": effort} if effort else {}),  # many models reject this field
            "textFormat": {
                "type": "json_schema",
                "structure": {"jsonSchema": {"name": "answer", "schema": json.dumps(schema)}},
            },
        },
    )
    # Anything else means a refusal or an incomplete answer, whose JSON cannot be trusted.
    if response["stopReason"] != "end_turn":
        raise ValueError(f"The model stopped early: {response['stopReason']}")
    return json.loads("".join(block.get("text", "") for block in response["output"]["message"]["content"]))
