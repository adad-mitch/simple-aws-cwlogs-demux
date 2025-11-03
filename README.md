# CloudWatch Logs Demux/Mux Module

A simple Terraform module that creates a Lambda function to demultiplex (and also can sort of multiplex as well) CloudWatch log subscription filters. This works around the 2-filter limit by allowing you to route different log patterns to different SNS topics based on the source subscription filter and regex matching.

I will say this is definitely something of a hack, but it's a hack that may be of value. Bear in mind if you're streaming _loads_ of logs into this Lambda (if we're talking millions and millions), the costs will add up. Smaller-scale though, this should be dirt cheap.

## Usage

```hcl
module "cwlogs_demux" {
  source = "./path/to/this/module"

  function_name = "my-log-demux"

  # Source-specific filters (only apply to logs from specific subscription filters)
  source_filters = {
    "lambda-app-logs" = {
      filters = [
        {
          name            = "lambda-errors"
          regex_pattern   = "ERROR|FATAL"
          sns_topic_arn   = "arn:aws:sns:us-east-1:123456789012:lambda-error-alerts"
        }
      ]
    },
    "api-gateway-logs" = {
      filters = [
        {
          name            = "api-5xx-errors"
          regex_pattern   = "5[0-9]{2}"
          sns_topic_arn   = "arn:aws:sns:us-east-1:123456789012:api-error-alerts"
        }
      ]
    }
  }

  # Catch-all filters (apply to logs from any source)
  catch_all_filters = [
    {
      name            = "all-critical-errors"
      regex_pattern   = "CRITICAL|FATAL"
      sns_topic_arn   = "arn:aws:sns:us-east-1:123456789012:critical-alerts"
    }
  ]
}
```

## How it works

1. Set up CloudWatch log subscription filters to send logs to this Lambda
2. The Lambda reads the source subscription filter name from incoming logs
3. It first checks source-specific filters for that subscription filter
4. Then it checks catch-all filters that apply to logs from any source
5. When matches are found, it publishes to the corresponding SNS topics
6. The payload is modified to show the specific filter name instead of the generic subscription filter name
7. If a log matches multiple filters, it will be sent to all matching destinations (allows for cross-cutting concerns like error monitoring + SSL auditing)

## Filter Types

This module supports two types of filters:

### Regex Filters
Match log messages using regular expressions (default behavior):
```hcl
{
  name          = "error-logs"
  type          = "regex"  # optional, defaults to "regex"
  pattern       = "ERROR|FATAL|Exception"
  sns_topic_arn = "arn:aws:sns:us-east-1:123456789012:error-alerts"
}
```

### JMESPath Filters
Query structured JSON logs using JMESPath expressions:
```hcl
{
  name           = "high-duration"
  type           = "jmespath"
  pattern        = "fields.duration"
  expected_value = 5000  # Match when duration > 5000
  sns_topic_arn  = "arn:aws:sns:us-east-1:123456789012:perf-alerts"
}

# Or check for existence (truthy check)
{
  name          = "has-error-field"
  type          = "jmespath"
  pattern       = "error"  # Matches if "error" field exists and is truthy
  sns_topic_arn = "arn:aws:sns:us-east-1:123456789012:error-alerts"
}
```

## Variables

- `function_name` - Name of the Lambda function (default: "cwlogs-demux")
- `source_filters` - Map of source subscription filter names to their specific filter configurations
- `catch_all_filters` - List of catch-all filter configurations that apply to logs from any source

### Filter Configuration Object
- `name` - Name for this specific filter
- `type` - Filter type: "regex" or "jmespath" (optional, defaults to "regex")
- `pattern` - Regex pattern or JMESPath expression
- `expected_value` - For JMESPath: expected value to match (optional, uses truthy check if omitted)
- `sns_topic_arn` - SNS topic to send matched logs to

## Outputs

- `lambda_function_arn` - ARN of the created Lambda function
- `lambda_function_name` - Name of the Lambda function
- `lambda_role_arn` - ARN of the Lambda execution role

## Setting up the log subscription

After deploying this module, create a log subscription filter pointing to the Lambda:

```bash
aws logs put-subscription-filter \
  --log-group-name "/aws/lambda/your-function" \
  --filter-name "demux-filter" \
  --filter-pattern "" \
  --destination-arn "arn:aws:lambda:<region>:<account>:function:<your-function>"
```
