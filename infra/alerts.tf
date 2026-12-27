# Carries the weekly report and the failure alarms.
resource "aws_sns_topic" "reports" {
  name = "${var.project}-reports"
}

# AWS emails a confirmation link after the first apply. Nothing is delivered until it is clicked.
resource "aws_sns_topic_subscription" "email" {
  topic_arn = aws_sns_topic.reports.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

resource "aws_cloudwatch_metric_alarm" "errors" {
  # A few failed items are normal in "process"; any failure matters in the two others.
  for_each = { collect = 1, process = 5, analyze = 1 }

  alarm_name          = "${var.project}-${each.key}-errors"
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  dimensions          = { FunctionName = aws_lambda_function.function[each.key].function_name }
  statistic           = "Sum"
  period              = 3600
  evaluation_periods  = 1
  threshold           = each.value
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.reports.arn]
}
