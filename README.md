# Supreme Court Case Scraper

This project contains a Python script to scrape case details from the Supreme Court of India website. It uses a combination of web scraping and web automation tools to fetch the data and then generates a PDF report.

## Features

*   **Web Scraping**: Navigates to the Supreme Court website, enters case details, and handles the page interactions to display the information.
*   **HTML Parsing**: Parses the HTML of the case details page to extract all the relevant tables and data.
*   **PDF Generation**: Creates a well-formatted PDF document from the scraped data.
*   **Web API**: Provides a simple Flask-based API to trigger the scraping process and download the generated PDF.

## How it Works

1.  **Automation**: The script uses `playwright` to launch a browser, go to the case status page, and fill in the form with the provided case type, number, and year. It waits for the user to manually solve the CAPTCHA.
2.  **Scraping**: Once the case details are loaded, it programmatically clicks on all the expandable sections to ensure all data is visible. It then captures the full HTML of the page.
3.  **Parsing**: `BeautifulSoup4` is used to parse the HTML and extract the data from all the tables, organizing it into sections.
4.  **PDF Creation**: The extracted data is then used to generate a PDF using the `fpdf` library.
5.  **API**: The script runs a `flask` web server with an endpoint (`/scrape-case`) that you can call to initiate the process and receive the PDF.

## Usage

1.  Run the `main.py` script.
2.  The script will start a web server on `http://localhost:5000`.
3.  Send a POST request to `http://localhost:5000/scrape-case` with a JSON body like this:

    ```json
    {
        "case_type": "CRIMINAL APPEAL",
        "case_number": "789",
        "year": "2021"
    }
    ```

4.  A browser window will open and navigate to the website. You will need to solve the CAPTCHA in the browser.
5.  The script will then take over, scrape the data, and your API client will receive a PDF file as a response.
