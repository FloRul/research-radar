variable "account_id" {
  description = "The only AWS account this configuration may be applied to."
  type        = string

  validation {
    condition     = can(regex("^[0-9]{12}$", var.account_id))
    error_message = "account_id must be 12 digits."
  }
}

variable "aws_profile" {
  description = "AWS CLI profile for that account. Required, so the default profile is never used by accident."
  type        = string
}

variable "region" {
  description = "AWS Region for every resource."
  type        = string
  default     = "us-east-1"
}

variable "project" {
  description = "Prefix for resource names and value of the Project tag."
  type        = string
  default     = "research-radar"
}

variable "alert_email" {
  description = "Address that receives the budget alerts."
  type        = string
}

variable "monthly_budget_usd" {
  description = "Monthly budget for the whole account. It sends alerts and does not stop spending."
  type        = number
  default     = 5
}

variable "embedding_dimension" {
  description = "Vector size. Must match the embedding model output; changing it recreates the index."
  type        = number
  default     = 1024

  validation {
    condition     = contains([256, 512, 1024], var.embedding_dimension)
    error_message = "Titan Text Embeddings V2 supports 256, 512 or 1024 dimensions."
  }
}

# --- Topic ---

variable "arxiv_query" {
  description = "arXiv API query. The date range is added by the collector."
  type        = string
  default     = "(cat:cs.CR OR cat:cs.SE OR cat:cs.AI OR cat:cs.CL) AND ti:agent AND (abs:reliability OR abs:failure OR abs:security OR abs:attack OR abs:safety)"
}

variable "topic_pattern" {
  description = "Regular expression that Hugging Face papers and blog posts must match (case-insensitive)."
  type        = string
  default     = "(?=.*\\bagent(s|ic)?\\b)(?=.*\\b(reliab|fail|secur|attack|safe|hallucinat|fabricat|robust|guardrail|permission|sandbox))"
}

# --- Models. Check their status and price in your Region before deploying. ---

variable "extraction_model_id" {
  description = "Cheap Bedrock model that extracts statements. Must support structured output."
  type        = string
  default     = "zai.glm-4.7-flash"
}

variable "extraction_effort" {
  description = "Effort level of the extraction model. Leave empty for models without this setting."
  type        = string
  default     = ""
}

variable "judge_model_id" {
  description = "Stronger Bedrock model that judges candidates. Must support structured output."
  type        = string
  default     = "global.amazon.ergo-1.0"
}

variable "judge_effort" {
  description = "Effort level of the judging model. Leave empty for models without this setting."
  type        = string
  default     = ""
}

variable "embedding_model_id" {
  description = "Bedrock embedding model. Changing it means embedding everything again."
  type        = string
  default     = "amazon.titan-embed-text-v2:0"
}

variable "model_prices" {
  description = "USD per million tokens, used only by the dashboard. Add the price of any model you switch to."
  type        = map(object({ input = number, output = number }))
  default = {
    "zai.glm-4.7-flash"            = { input = 0.07, output = 0.40 }
    "global.amazon.ergo-1.0"       = { input = 1, output = 3 }
    "amazon.titan-embed-text-v2:0" = { input = 0.02, output = 0 }
  }
}

# --- Limits and tuning ---

variable "max_items_per_run" {
  description = "Default number of items processed per run. This is the main cost limit."
  type        = number
  default     = 40
}

variable "max_items_backfill" {
  description = "Highest value a manual run may ask for with max_items."
  type        = number
  default     = 200
}

variable "max_distance" {
  description = "Cosine distance under which two limitations count as the same. Chosen on October 2026 papers."
  type        = number
  default     = 0.5
}

variable "min_items" {
  description = "Number of different items that must state a limitation for it to count as recurring."
  type        = number
  default     = 3
}

# --- Schedules ---

variable "nightly_enabled" {
  description = "Turn on the nightly collection and extraction."
  type        = bool
  default     = false
}

variable "weekly_enabled" {
  description = "Turn on the weekly analysis and its email. Keep off until the method is checked on another month."
  type        = bool
  default     = false
}

variable "timezone" {
  description = "Time zone of the schedules."
  type        = string
  default     = "America/Toronto"
}
