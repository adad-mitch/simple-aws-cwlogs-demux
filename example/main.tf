# Create some SNS topics for testing
resource "aws_sns_topic" "error_alerts" {
  name = "error-alerts"
}

resource "aws_sns_topic" "auth_alerts" {
  name = "auth-alerts"
}

module "cwlogs_demux" {
  source = "../"
  
  function_name = "my-log-demux"
  
  # Source-specific filters (only apply to logs from specific subscription filters)
  source_filters = {
    "lambda-app-logs" = {
      filters = [
        {
          name          = "lambda-auth-failures"
          type          = "regex"
          pattern       = "authentication.*failed|unauthorized"
          sns_topic_arn = aws_sns_topic.auth_alerts.arn
        },
        {
          name           = "interesting-endpoint-queries"
          type           = "jmespath"
          pattern        = "requestParameters.path"
          expected_value = "/spooky/my-interesting-endpoint"
          sns_topic_arn  = aws_sns_topic.error_alerts.arn
        }
      ]
    },
    "api-gateway-logs" = {
      filters = [
        {
          name          = "api-5xx-errors"
          type          = "regex"
          pattern       = "5[0-9]{2}"
          sns_topic_arn = aws_sns_topic.error_alerts.arn
        },
      ]
    }
  }
  
  # Catch-all filters (apply to logs from any source)
  catch_all_filters = [
    {
      name          = "all-critical-errors"
      type          = "regex"
      pattern       = "CRITICAL|FATAL"
      sns_topic_arn = aws_sns_topic.error_alerts.arn
    },
  ]
}
