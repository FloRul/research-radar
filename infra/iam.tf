# One role per function, limited to the S3 prefixes, models and vector actions it uses.

locals {
  bucket_arn = aws_s3_bucket.data.arn
  index_arn  = aws_s3vectors_index.statements.index_arn

  models_by_function = {
    process = [var.extraction_model_id, var.embedding_model_id]
    analyze = [var.judge_model_id]
  }

  # A model ID such as "global.amazon.ergo-1.0" is an inference profile, which routes to the
  # underlying model in any Region. Both the profile and the model must be allowed.
  model_arns = {
    for name, ids in local.models_by_function : name => flatten([
      for id in ids : [
        "arn:aws:bedrock:*::foundation-model/${replace(id, "/^(us|global)\\./", "")}",
        "arn:aws:bedrock:${var.region}:${var.account_id}:inference-profile/${id}",
      ]
    ])
  }

  statements = {
    collect = [
      { actions = ["s3:PutObject"], resources = ["${local.bucket_arn}/raw/*"] },
    ]
    process = [
      { actions = ["s3:GetObject"], resources = ["${local.bucket_arn}/raw/*"] },
      { actions = ["s3:PutObject"], resources = ["${local.bucket_arn}/extracted/*"] },
      { actions = ["s3vectors:PutVectors"], resources = [local.index_arn] },
      { actions = ["bedrock:InvokeModel"], resources = local.model_arns["process"] },
    ]
    analyze = [
      { actions = ["s3:GetObject"], resources = ["${local.bucket_arn}/extracted/*"] },
      { actions = ["s3:PutObject"], resources = ["${local.bucket_arn}/reports/*"] },
      { actions = ["s3vectors:QueryVectors", "s3vectors:GetVectors"], resources = [local.index_arn] },
      { actions = ["bedrock:InvokeModel"], resources = local.model_arns["analyze"] },
      { actions = ["sns:Publish"], resources = [aws_sns_topic.reports.arn] },
    ]
  }
}

data "aws_iam_policy_document" "lambda_trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

data "aws_iam_policy_document" "function" {
  for_each = local.functions

  statement {
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.function[each.key].arn}:*"]
  }

  statement {
    actions   = ["s3:ListBucket"]
    resources = [local.bucket_arn]
  }

  dynamic "statement" {
    for_each = local.statements[each.key]
    content {
      actions   = statement.value.actions
      resources = statement.value.resources
    }
  }
}

resource "aws_iam_role" "function" {
  for_each = local.functions

  name               = "${var.project}-${each.key}"
  assume_role_policy = data.aws_iam_policy_document.lambda_trust.json
}

resource "aws_iam_role_policy" "function" {
  for_each = local.functions

  name   = "access"
  role   = aws_iam_role.function[each.key].id
  policy = data.aws_iam_policy_document.function[each.key].json
}

# Step Functions
data "aws_iam_policy_document" "nightly_trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["states.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [var.account_id]
    }
  }
}

data "aws_iam_policy_document" "nightly" {
  statement {
    actions   = ["lambda:InvokeFunction"]
    resources = [for name in ["collect", "process"] : aws_lambda_function.function[name].arn]
  }
}

resource "aws_iam_role" "nightly" {
  name               = "${var.project}-nightly"
  assume_role_policy = data.aws_iam_policy_document.nightly_trust.json
}

resource "aws_iam_role_policy" "nightly" {
  name   = "invoke-functions"
  role   = aws_iam_role.nightly.id
  policy = data.aws_iam_policy_document.nightly.json
}

# EventBridge Scheduler
data "aws_iam_policy_document" "scheduler_trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["scheduler.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [var.account_id]
    }
  }
}

data "aws_iam_policy_document" "scheduler" {
  statement {
    actions   = ["states:StartExecution"]
    resources = [aws_sfn_state_machine.nightly.arn]
  }
  statement {
    actions   = ["lambda:InvokeFunction"]
    resources = [aws_lambda_function.function["analyze"].arn]
  }
}

resource "aws_iam_role" "scheduler" {
  name               = "${var.project}-scheduler"
  assume_role_policy = data.aws_iam_policy_document.scheduler_trust.json
}

resource "aws_iam_role_policy" "scheduler" {
  name   = "start-runs"
  role   = aws_iam_role.scheduler.id
  policy = data.aws_iam_policy_document.scheduler.json
}
