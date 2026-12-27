resource "aws_sfn_state_machine" "nightly" {
  name     = "${var.project}-nightly"
  role_arn = aws_iam_role.nightly.arn

  definition = jsonencode({
    Comment = "Collect new items, then process each one."
    StartAt = "Collect"
    States = {
      Collect = {
        Type     = "Task"
        Resource = aws_lambda_function.function["collect"].arn
        Next     = "ProcessItems"
      }
      ProcessItems = {
        Type           = "Map"
        ItemsPath      = "$.items"
        MaxConcurrency = 4
        ItemProcessor = {
          ProcessorConfig = { Mode = "INLINE" }
          StartAt         = "Process"
          States = {
            Process = {
              Type     = "Task"
              Resource = aws_lambda_function.function["process"].arn
              Retry = [{
                ErrorEquals     = ["States.TaskFailed"]
                IntervalSeconds = 5
                BackoffRate     = 3
                MaxAttempts     = 2
              }]
              # One bad item must not stop the others. The next nightly run picks it up again.
              Catch = [{ ErrorEquals = ["States.ALL"], Next = "Skipped" }]
              End   = true
            }
            Skipped = { Type = "Pass", End = true }
          }
        }
        End = true
      }
    }
  })
}

resource "aws_scheduler_schedule" "nightly" {
  name                         = "${var.project}-nightly"
  schedule_expression          = "cron(0 2 * * ? *)"
  schedule_expression_timezone = var.timezone
  state                        = var.nightly_enabled ? "ENABLED" : "DISABLED"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_sfn_state_machine.nightly.arn
    role_arn = aws_iam_role.scheduler.arn
    input    = "{}"
  }
}

resource "aws_scheduler_schedule" "weekly" {
  name                         = "${var.project}-weekly"
  schedule_expression          = "cron(0 7 ? * MON *)"
  schedule_expression_timezone = var.timezone
  state                        = var.weekly_enabled ? "ENABLED" : "DISABLED"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_lambda_function.function["analyze"].arn
    role_arn = aws_iam_role.scheduler.arn
    input    = "{}"
  }
}
