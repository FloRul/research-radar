output "data_bucket" {
  description = "Bucket for raw text, extractions and reports."
  value       = aws_s3_bucket.data.bucket
}

output "vector_index_arn" {
  description = "ARN of the statements vector index."
  value       = aws_s3vectors_index.statements.index_arn
}

output "nightly_state_machine_arn" {
  description = "State machine to start for a manual run or a backfill."
  value       = aws_sfn_state_machine.nightly.arn
}

output "analyze_function" {
  description = "Function to invoke for the acceptance test."
  value       = aws_lambda_function.function["analyze"].function_name
}
