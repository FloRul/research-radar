# Follow a run live, or look back at last night's. The time range is chosen at the top of the page.
# It only reads metrics and logs that AWS already records, so the functions publish nothing extra.
locals {
  function_names = { for key, function in aws_lambda_function.function : key => function.function_name }
  log_sources    = { for key, group in aws_cloudwatch_log_group.function : key => "SOURCE '${group.name}'" }
  process_name   = local.function_names["process"]

  # A retried item counts as several calls, so successes are calls minus errors.
  item_metrics = [
    [{ expression = "calls - errors", label = "Processed", id = "processed", color = "#2ca02c" }],
    ["AWS/Lambda", "Errors", "FunctionName", local.process_name, { label = "Failed attempts", id = "errors", color = "#d62728" }],
    ["AWS/Lambda", "Invocations", "FunctionName", local.process_name, { id = "calls", visible = false }],
  ]

  # Totals over the selected time range. AWS has no steady "running" metric for short pipelines,
  # so it is derived: a run counts as running if it started in the range and has not finished.
  dashboard_totals = [
    {
      title = "Nightly runs"
      metrics = [
        [{ expression = "FILL(started, 0) - FILL(succeeded, 0) - FILL(failed, 0) - FILL(aborted, 0) - FILL(expired, 0)", label = "Running", id = "running" }],
        ["AWS/States", "ExecutionsSucceeded", "StateMachineArn", aws_sfn_state_machine.nightly.arn, { label = "Succeeded", id = "succeeded", color = "#2ca02c" }],
        ["AWS/States", "ExecutionsFailed", "StateMachineArn", aws_sfn_state_machine.nightly.arn, { label = "Failed", id = "failed", color = "#d62728" }],
        ["AWS/States", "ExecutionsStarted", "StateMachineArn", aws_sfn_state_machine.nightly.arn, { id = "started", visible = false }],
        ["AWS/States", "ExecutionsAborted", "StateMachineArn", aws_sfn_state_machine.nightly.arn, { id = "aborted", visible = false }],
        ["AWS/States", "ExecutionsTimedOut", "StateMachineArn", aws_sfn_state_machine.nightly.arn, { id = "expired", visible = false }],
      ]
    },
    {
      title   = "Items"
      metrics = local.item_metrics
    },
  ]

  # Estimated cost of each task in US cents: model tokens plus Lambda time, at list price.
  lambda_usd_per_gb_second        = 0.0000133334 # arm64, us-east-1
  lambda_usd_per_million_requests = 0.20
  cost_tasks = [
    { id = "collecting", label = "Collecting", model = null, function = "collect" },
    { id = "extraction", label = "Extraction", model = var.extraction_model_id, function = "process" },
    { id = "embedding", label = "Embedding", model = var.embedding_model_id, function = null },
    { id = "judging", label = "Judging", model = var.judge_model_id, function = "analyze" },
  ]

  # Hidden source metrics, each with the factor that turns it into cents.
  cost_inputs = { for task in local.cost_tasks : task.id => concat(
    task.model == null ? [] : [
      { id = "${task.id}_in", metric = ["AWS/Bedrock", "InputTokenCount", "ModelId", task.model], cents = var.model_prices[task.model].input / 10000 },
      { id = "${task.id}_out", metric = ["AWS/Bedrock", "OutputTokenCount", "ModelId", task.model], cents = var.model_prices[task.model].output / 10000 },
    ],
    task.function == null ? [] : [
      # Duration is in milliseconds and memory in MB.
      { id = "${task.id}_ms", metric = ["AWS/Lambda", "Duration", "FunctionName", local.function_names[task.function]], cents = local.functions[task.function].memory / 1024 / 1000 * local.lambda_usd_per_gb_second * 100 },
      # Requests cost little, but mixing units also stops CloudWatch from labelling the cost "ms".
      { id = "${task.id}_calls", metric = ["AWS/Lambda", "Invocations", "FunctionName", local.function_names[task.function]], cents = local.lambda_usd_per_million_requests / 10000 },
    ],
  ) }

  # FILL keeps a task at zero, instead of blank, when it did not run.
  cost_metrics = concat(
    [for task in local.cost_tasks : [{
      expression = join(" + ", [for input in local.cost_inputs[task.id] : format("FILL(%s, 0) * %.12f", input.id, input.cents)])
      label      = task.label
      id         = task.id
    }]],
    flatten([for task in local.cost_tasks : [for input in local.cost_inputs[task.id] : { row = concat(input.metric, [{ id = input.id, visible = false }]) }]])[*].row,
  )
  cost_total = [[{ expression = join(" + ", local.cost_tasks[*].id), label = "Total", id = "total", color = "#333333" }]]

  dashboard_charts = [
    {
      title   = "Items processed"
      stat    = "Sum"
      metrics = local.item_metrics
    },
    {
      title = "Time per item (ms)"
      stat  = "p50"
      metrics = [
        ["AWS/Lambda", "Duration", "FunctionName", local.process_name, { label = "Median" }],
        ["AWS/Lambda", "Duration", "FunctionName", local.process_name, { label = "Slowest", stat = "Maximum" }],
      ]
    },
    {
      title = "Extraction model tokens (whole account)"
      stat  = "Sum"
      metrics = [
        ["AWS/Bedrock", "InputTokenCount", "ModelId", var.extraction_model_id, { label = "Input" }],
        ["AWS/Bedrock", "OutputTokenCount", "ModelId", var.extraction_model_id, { label = "Output" }],
      ]
    },
    {
      title = "Extraction model response time (ms)"
      stat  = "p50"
      metrics = [
        ["AWS/Bedrock", "InvocationLatency", "ModelId", var.extraction_model_id, { label = "Median" }],
        ["AWS/Bedrock", "InvocationLatency", "ModelId", var.extraction_model_id, { label = "95th percentile", stat = "p95" }],
      ]
    },
    {
      title = "Extraction model problems"
      stat  = "Sum"
      metrics = [
        ["AWS/Bedrock", "InvocationThrottles", "ModelId", var.extraction_model_id, { label = "Throttled" }],
        ["AWS/Bedrock", "InvocationClientErrors", "ModelId", var.extraction_model_id, { label = "Rejected requests" }],
        ["AWS/Bedrock", "InvocationServerErrors", "ModelId", var.extraction_model_id, { label = "Service errors" }],
      ]
    },
    {
      title = "Errors by step"
      stat  = "Sum"
      metrics = [for key in ["collect", "process", "analyze"] :
        ["AWS/Lambda", "Errors", "FunctionName", local.function_names[key], { label = key }]
      ]
    },
  ]

  dashboard_logs = [
    {
      title = "Latest activity"
      query = <<-EOT
        ${local.log_sources["collect"]} | ${local.log_sources["process"]}
        | filter @message like /^(Collecting|Processed): /
        | sort @timestamp desc
        | display @timestamp, @message
        | limit 100
      EOT
    },
    {
      title = "Collect runs"
      query = <<-EOT
        ${local.log_sources["collect"]}
        | filter @message like '"failed_sources"'
        | parse @message '"items": *, "found": *, "pending": *, "failed_sources": *}' as selected, found, to_process, failed_sources
        | sort @timestamp desc
        | display @timestamp, found, to_process, selected, failed_sources
        | limit 50
      EOT
    },
    {
      title = "Errors and warnings"
      query = <<-EOT
        ${join(" | ", values(local.log_sources))}
        | filter @message like /\[ERROR\]|Task timed out|Source failed|Full text failed|Candidate failed/
        | parse @log /research-radar-(?<step>\w+)$/
        | sort @timestamp desc
        | display @timestamp, step, @message
        | limit 100
      EOT
    },
  ]
}

resource "aws_cloudwatch_dashboard" "pipeline" {
  dashboard_name = var.project

  dashboard_body = jsonencode({
    start          = "-PT24H"
    periodOverride = "auto"
    widgets = concat(
      [for index, widget in local.dashboard_totals : {
        type = "metric", x = index * 9, y = 0, width = 9, height = 4
        properties = {
          title                = widget.title
          view                 = "singleValue"
          region               = var.region
          stat                 = "Sum"
          period               = 60
          setPeriodToTimeRange = true
          metrics              = widget.metrics
        }
      }],
      [{
        type = "alarm", x = 18, y = 0, width = 6, height = 4
        properties = {
          title  = "Alarms"
          alarms = [for key in ["collect", "process", "analyze"] : aws_cloudwatch_metric_alarm.errors[key].arn]
        }
      }],
      [
        {
          type = "metric", x = 0, y = 4, width = 12, height = 6
          properties = {
            title                = "Estimated cost by task, selected range (US cents)"
            view                 = "singleValue"
            region               = var.region
            stat                 = "Sum"
            period               = 60
            setPeriodToTimeRange = true
            metrics              = concat(local.cost_total, local.cost_metrics)
          }
        },
        {
          type = "metric", x = 12, y = 4, width = 12, height = 6
          properties = {
            title   = "Estimated cost over time (US cents)"
            view    = "timeSeries"
            stacked = true
            region  = var.region
            stat    = "Sum"
            period  = 60
            yAxis   = { left = { min = 0, label = "US cents", showUnits = false } } # otherwise shown as "ms"
            metrics = local.cost_metrics
          }
        },
      ],
      [for index, widget in local.dashboard_charts : {
        type = "metric", x = (index % 3) * 8, y = 10 + floor(index / 3) * 6, width = 8, height = 6
        properties = {
          title   = widget.title
          view    = "timeSeries"
          region  = var.region
          stat    = widget.stat
          period  = 60
          yAxis   = { left = { min = 0 } }
          metrics = widget.metrics
        }
      }],
      [for index, widget in local.dashboard_logs : {
        type = "log", x = index == 2 ? 0 : index * 12, y = index == 2 ? 30 : 22, width = index == 2 ? 24 : 12, height = 8
        properties = {
          title  = widget.title
          view   = "table"
          region = var.region
          query  = widget.query
        }
      }],
    )
  })
}

output "dashboard_url" {
  description = "Dashboard to follow the pipeline."
  value       = "https://${var.region}.console.aws.amazon.com/cloudwatch/home?region=${var.region}#dashboards/dashboard/${aws_cloudwatch_dashboard.pipeline.dashboard_name}"
}
