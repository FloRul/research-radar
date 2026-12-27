locals {
  common_environment = {
    DATA_BUCKET   = aws_s3_bucket.data.bucket
    VECTOR_BUCKET = aws_s3vectors_vector_bucket.main.vector_bucket_name
    VECTOR_INDEX  = aws_s3vectors_index.statements.index_name
  }

  functions = {
    collect = {
      timeout = 900
      memory  = 512
      environment = {
        ARXIV_QUERY     = var.arxiv_query
        TOPIC_PATTERN   = var.topic_pattern
        MAX_ITEMS       = var.max_items_per_run
        MAX_ITEMS_LIMIT = var.max_items_backfill
      }
    }
    process = {
      timeout = 120
      memory  = 256
      environment = {
        EXTRACTION_MODEL_ID = var.extraction_model_id
        EXTRACTION_EFFORT   = var.extraction_effort
        EMBEDDING_MODEL_ID  = var.embedding_model_id
        EMBEDDING_DIMENSION = var.embedding_dimension
      }
    }
    analyze = {
      timeout = 900
      memory  = 1024
      environment = {
        JUDGE_MODEL_ID = var.judge_model_id
        JUDGE_EFFORT   = var.judge_effort
        MAX_DISTANCE   = var.max_distance
        MIN_ITEMS      = var.min_items
        TOPIC_ARN      = aws_sns_topic.reports.arn
      }
    }
  }
}

data "archive_file" "code" {
  type        = "zip"
  source_dir  = "${path.module}/../src"
  output_path = "${path.module}/../build/lambda.zip"
  excludes    = ["**/__pycache__/**"]
}

resource "aws_cloudwatch_log_group" "function" {
  for_each = local.functions

  name              = "/aws/lambda/${var.project}-${each.key}"
  retention_in_days = 30
}

resource "aws_lambda_function" "function" {
  for_each = local.functions

  function_name    = "${var.project}-${each.key}"
  role             = aws_iam_role.function[each.key].arn
  handler          = "radar.${each.key}.handler"
  runtime          = "python3.13"
  architectures    = ["arm64"]
  filename         = data.archive_file.code.output_path
  source_code_hash = data.archive_file.code.output_base64sha256
  timeout          = each.value.timeout
  memory_size      = each.value.memory

  environment {
    variables = merge(local.common_environment, each.value.environment)
  }

  depends_on = [aws_cloudwatch_log_group.function, aws_iam_role_policy.function]
}

# Lambda retries failed asynchronous calls twice by default, which would pay for the models again.
resource "aws_lambda_function_event_invoke_config" "analyze" {
  function_name          = aws_lambda_function.function["analyze"].function_name
  maximum_retry_attempts = 0
}
