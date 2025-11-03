resource "aws_lambda_function" "cwlogs_demux" {
  filename         = data.archive_file.lambda_zip.output_path
  function_name    = var.function_name
  role             = aws_iam_role.lambda_role.arn
  handler          = "lambda_function.lambda_handler"
  runtime          = "python3.13"
  timeout          = 60
  source_code_hash = data.archive_file.lambda_zip.output_base64sha256

  depends_on = [aws_cloudwatch_log_group.lambda_logs]
}

# Lambda deployment package
data "archive_file" "lambda_zip" {
  type        = "zip"
  output_path = "${path.module}/src/package/lambda_function.zip"
  
  source {
    content  = file("${path.module}/src/lambda_function.py")
    filename = "lambda_function.py"
  }
  
  source {
    content = jsonencode({
      source_filters    = var.source_filters
      catch_all_filters = var.catch_all_filters
    })
    filename = "config.json"
  }
}
