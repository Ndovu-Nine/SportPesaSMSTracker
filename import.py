import requests
import json

def post_sms_data_from_file(file_path: str):
    """
    Reads a file where each non-empty line is a JSON object,
    and posts it to the specified SMS endpoint.

    Args:
        file_path (str): The path to the file containing the JSON data.
    """
    endpoint_url = "http://yourip:port/sms"

    print(f"Starting to process file: {file_path}")

    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            for line_num, line in enumerate(f, 1):
                # Remove leading/trailing whitespace
                stripped_line = line.strip()

                # Process only if the line is not empty
                if stripped_line:
                    try:
                        # Parse the line as a JSON object
                        data = json.loads(stripped_line)

                        # Send the POST request with the JSON payload
                        response = requests.post(endpoint_url, json=data)

                        # Check if the request was successful
                        if response.status_code == 200:
                            print(f"Line {line_num}: Successfully posted. Server response: {response.json()}")
                        else:
                            print(f"Line {line_num}: Failed to post. Status: {response.status_code}, Response: {response.text}")

                    except json.JSONDecodeError:
                        print(f"Line {line_num}: Invalid JSON, skipping line: '{stripped_line}'")
                    except requests.exceptions.RequestException as e:
                        print(f"Line {line_num}: Request failed due to an error: {e}")

    except FileNotFoundError:
        print(f"Error: The file '{file_path}' was not found.")
    except Exception as e:
        print(f"An unexpected error occurred: {e}")

    print("Finished processing file.")

# --- Example of how to use the function ---
if __name__ == '__main__':
    # Provide the full path to your data file
    file_to_process = r'e:\SportPesaSMS..txt'
    post_sms_data_from_file(file_to_process)
