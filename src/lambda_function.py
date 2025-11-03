import json
import gzip
import base64
import boto3
import re
import logging
import jmespath

logger = logging.getLogger()
logger.setLevel(logging.INFO)

sns = boto3.client('sns')


def load_config():
    """Load the filter configuration from config.json"""
    try:
        with open('config.json', 'r') as f:
            return json.load(f)
    except Exception as e:
        logger.error(f"Failed to load config: {e}")
        raise


def decode_log_data(record):
    """Decode CloudWatch logs data from subscription filter event"""
    # CloudWatch Logs subscription filters send data in awslogs.data (base64 + gzip)
    if 'awslogs' in record and 'data' in record['awslogs']:
        logger.info("Found awslogs.data - decoding CloudWatch Logs subscription filter data")
        compressed_payload = base64.b64decode(record['awslogs']['data'])
        uncompressed_payload = gzip.decompress(compressed_payload)
        return json.loads(uncompressed_payload)
    else:
        logger.error(f"Unknown record format. Record keys: {list(record.keys())}")
        raise ValueError(f"Unsupported record format. Expected 'awslogs' key, got: {list(record.keys())}")


def get_subscription_filter_name(log_data):
    """Extract the subscription filter name from log data"""
    subscription_filters = log_data.get('subscriptionFilters', [])
    return subscription_filters[0] if subscription_filters else None


def check_message_against_filters(message, filters):
    """Check if a log message matches any of the provided filters"""
    matches = []
    logger.info(f"Checking message against {len(filters)} filters")
    logger.info(f"Message preview: {message[:200]}...")
    
    for filter_config in filters:
        filter_type = filter_config.get('type', 'regex')
        filter_name = filter_config.get('name', 'unnamed')
        
        logger.info(f"Testing filter '{filter_name}' (type: {filter_type})")
        
        if filter_type == 'regex':
            pattern = filter_config['pattern']
            logger.info(f"Regex pattern: {pattern}")
            if re.search(pattern, message):
                logger.info(f"✓ MATCH: Filter '{filter_name}' matched!")
                matches.append(filter_config)
            else:
                logger.info(f"✗ NO MATCH: Filter '{filter_name}' did not match")
        
        elif filter_type == 'jmespath':
            try:
                # Try to parse the message as JSON
                log_json = json.loads(message)
                logger.info(f"Successfully parsed message as JSON: {log_json}")
                
                jmespath_expr = filter_config['pattern']
                logger.info(f"JMESPath expression: {jmespath_expr}")
                result = jmespath.search(jmespath_expr, log_json)
                logger.info(f"JMESPath result: {result}")
                
                # Check if the JMESPath expression returned a truthy value
                # or if there's an expected_value to compare against
                expected_value = filter_config.get('expected_value')
                if expected_value is not None:
                    logger.info(f"Expected value: {expected_value}")
                    if result == expected_value:
                        logger.info(f"✓ MATCH: Filter '{filter_name}' matched expected value!")
                        matches.append(filter_config)
                    else:
                        logger.info(f"✗ NO MATCH: Filter '{filter_name}' - result {result} != expected {expected_value}")
                elif result:  # Truthy check if no expected_value specified
                    logger.info(f"✓ MATCH: Filter '{filter_name}' matched (truthy check)!")
                    matches.append(filter_config)
                else:
                    logger.info(f"✗ NO MATCH: Filter '{filter_name}' - result is falsy: {result}")
                    
            except json.JSONDecodeError as e:
                logger.info(f"✗ NO MATCH: Filter '{filter_name}' - message is not valid JSON: {e}")
                continue
            except Exception as e:
                logger.error(f"✗ ERROR: Filter '{filter_name}' - JMESPath error: {e}")
                continue
    
    logger.info(f"Total matches found: {len(matches)}")
    return matches


def create_modified_payload(log_data, log_event, filter_name):
    """Create a modified log payload with specific filter name"""
    modified_log_data = log_data.copy()
    modified_log_data['subscriptionFilters'] = [filter_name]
    modified_log_data['logEvents'] = [log_event]
    return modified_log_data


def publish_to_sns(topic_arn, payload, filter_name):
    """Publish log data to SNS topic"""
    try:
        response = sns.publish(
            TopicArn=topic_arn,
            Message=json.dumps(payload),
            Subject=f"CloudWatch Log - {filter_name}"
        )
        logger.info(f"Published to SNS topic {topic_arn}: {response['MessageId']}")
        return True
    except Exception as e:
        logger.error(f"Failed to publish to SNS topic {topic_arn}: {e}")
        return False


def process_log_event(log_event, log_data, config, source_filter_name):
    """Process a single log event against all applicable filters"""
    message = log_event.get('message', '')
    timestamp = log_event.get('timestamp', 'unknown')
    
    logger.info(f"=== Processing log event (timestamp: {timestamp}) ===")
    logger.info(f"Source filter: {source_filter_name}")
    logger.info(f"Message: {message}")
    
    total_matches = 0
    
    # First, check source-specific filters
    if source_filter_name and source_filter_name in config.get('source_filters', {}):
        logger.info(f"Checking source-specific filters for '{source_filter_name}'")
        source_config = config['source_filters'][source_filter_name]
        source_filters = source_config.get('filters', [])
        logger.info(f"Found {len(source_filters)} source-specific filters")
        
        matches = check_message_against_filters(message, source_filters)
        
        for match in matches:
            logger.info(f"Publishing source-specific match '{match['name']}' to {match['sns_topic_arn']}")
            payload = create_modified_payload(log_data, log_event, match['name'])
            success = publish_to_sns(match['sns_topic_arn'], payload, match['name'])
            if success:
                total_matches += 1
    else:
        if source_filter_name:
            logger.info(f"No source-specific filters found for '{source_filter_name}'")
        else:
            logger.info("No source filter name found in log data")
    
    # Then, check catch-all filters
    catch_all_filters = config.get('catch_all_filters', [])
    logger.info(f"Checking {len(catch_all_filters)} catch-all filters")
    
    if catch_all_filters:
        matches = check_message_against_filters(message, catch_all_filters)
        
        for match in matches:
            logger.info(f"Publishing catch-all match '{match['name']}' to {match['sns_topic_arn']}")
            payload = create_modified_payload(log_data, log_event, match['name'])
            success = publish_to_sns(match['sns_topic_arn'], payload, match['name'])
            if success:
                total_matches += 1
    
    logger.info(f"=== Finished processing log event. Total successful publishes: {total_matches} ===")
    return total_matches


def lambda_handler(event, context):
    """
    Lambda handler to demultiplex CloudWatch logs based on source subscription filter
    and regex patterns, routing them to different SNS topics.
    """
    
    logger.info("=== Lambda handler started ===")
    logger.info(f"Event: {json.dumps(event, default=str)}")
    
    # Load configuration
    try:
        config = load_config()
        logger.info(f"Loaded config: {json.dumps(config, indent=2)}")
    except Exception as e:
        logger.error(f"Failed to load config: {e}")
        return {'statusCode': 500, 'body': 'Config load error'}
    
    total_records = len(event.get('Records', []))
    logger.info(f"Processing {total_records} records")
    
    total_events_processed = 0
    total_matches = 0
    
    if 'Records' in event:
        records = event['Records']
        logger.info(f"Found {len(records)} records in event.Records")
    else:
        logger.error(f"Unknown event format. Event keys: {list(event.keys())}")
        return {'statusCode': 400, 'body': f'Unsupported event format. Expected Records, got: {list(event.keys())}'}
    
    # Process each record
    for i, record in enumerate(records):
        try:
            logger.info(f"--- Processing record {i+1}/{len(records)} ---")
            logger.info(f"Record keys: {list(record.keys())}")
            
            log_data = decode_log_data(record)
            logger.info(f"Decoded log data keys: {list(log_data.keys())}")
            
            source_filter_name = get_subscription_filter_name(log_data)
            logger.info(f"Source subscription filter: {source_filter_name}")
            
            log_events = log_data.get('logEvents', [])
            logger.info(f"Found {len(log_events)} log events in this record")
            
            for j, log_event in enumerate(log_events):
                logger.info(f"Processing log event {j+1}/{len(log_events)}")
                matches = process_log_event(log_event, log_data, config, source_filter_name)
                total_matches += matches
                total_events_processed += 1
                        
        except Exception as e:
            logger.error(f"Error processing record {i+1}: {e}")
            import traceback
            logger.error(f"Traceback: {traceback.format_exc()}")
            if "Unsupported record format" in str(e):
                return {'statusCode': 400, 'body': f'Critical error: {str(e)}'}
            continue
    
    logger.info(f"=== Lambda handler completed ===")
    logger.info(f"Total events processed: {total_events_processed}")
    logger.info(f"Total successful matches: {total_matches}")
    
    return {
        'statusCode': 200, 
        'body': f'Processing complete. Processed {total_events_processed} events with {total_matches} matches.'
    }
