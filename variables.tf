variable "function_name" {
  description = "Name to give to the Lambda function."
  type        = string
  default     = "cwlogs-demux"
}

variable "source_filters" {
  description = "Map of source subscription filter names to their specific filter configurations."
  type = map(object({
    filters = list(object({
      name           = string                # Name for this specific filter
      type           = optional(string, "regex") # Filter type: "regex" or "jmespath"
      pattern        = string                # Regex pattern or JMESPath expression
      expected_value = optional(any)        # For JMESPath: expected value to match (optional)
      sns_topic_arn  = string               # SNS topic to send matched logs to
    }))
  }))
  default = {}
}

variable "catch_all_filters" {
  description = "List of catch-all filter configurations that apply to logs from any source."
  type = list(object({
    name           = string                # Name for this specific filter
    type           = optional(string, "regex") # Filter type: "regex" or "jmespath"
    pattern        = string                # Regex pattern or JMESPath expression
    expected_value = optional(any)        # For JMESPath: expected value to match (optional)
    sns_topic_arn  = string               # SNS topic to send matched logs to
  }))
  default = []
}
