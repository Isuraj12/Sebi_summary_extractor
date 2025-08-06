import pandas as pd
from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, NoSuchElementException, StaleElementReferenceException, WebDriverException
from webdriver_manager.chrome import ChromeDriverManager
import logging
import json
import requests
import asyncio
import re 
import streamlit as st
import os 

from dotenv import load_dotenv
load_dotenv()

# Setup basic logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

# --- Helper for WebDriver initialization ---
def initialize_driver():
    """Initializes and returns a headless Chrome WebDriver."""
    chrome_options = Options()
    chrome_options.add_argument("--headless")
    chrome_options.add_argument("--no-sandbox")
    chrome_options.add_argument("--disable-dev-shm-usage")
    chrome_options.add_argument("user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/99.0.4844.51 Safari/537.36")
    try:
        service = Service(ChromeDriverManager().install())
        driver = webdriver.Chrome(service=service, options=chrome_options)
        return driver
    except WebDriverException as e:
        logging.error(f"Failed to initialize WebDriver: {e}")
        logging.error("This might be due to Chrome browser not being correctly installed or accessible in this environment. "
                      "Please ensure Google Chrome is available on the system where this script is executed.")
        return None

# --- Function to extract circulars from a single page ---
def extract_sebi_circulars_on_page(page_number: int) -> pd.DataFrame:
    """
    Extracts circulars from a specific page number on the SEBI website.
    """
    if page_number <= 0:
        logging.warning("Page number must be a positive integer.")
        return pd.DataFrame()

    driver = initialize_driver()
    if not driver:
        return pd.DataFrame()

    url = "https://www.sebi.gov.in/sebiweb/home/HomeAction.do?doListing=yes&sid=1&ssid=7&smid=0"
    logging.info(f"Navigating to URL: {url} to reach page {page_number}")
    driver.get(url)

    current_page = 1
    while current_page < page_number:
        try:
            old_table_element = WebDriverWait(driver, 15).until(EC.presence_of_element_located((By.ID, 'sample_1')))
            next_button_xpath = "//a[@title='Next']"
            next_button = WebDriverWait(driver, 5).until(EC.element_to_be_clickable((By.XPATH, next_button_xpath)))
            driver.execute_script("arguments[0].click();", next_button)
            WebDriverWait(driver, 15).until(EC.staleness_of(old_table_element))
            WebDriverWait(driver, 15).until(EC.presence_of_element_located((By.ID, 'sample_1')))
            current_page += 1
        except (NoSuchElementException, TimeoutException, StaleElementReferenceException) as e:
            logging.warning(f"Could not find 'Next' button or reached end of pages before reaching page {page_number}. Error: {e}")
            if driver: driver.quit()
            return pd.DataFrame()

    try:
        WebDriverWait(driver, 15).until(EC.presence_of_element_located((By.ID, 'sample_1')))
        soup = BeautifulSoup(driver.page_source, 'html.parser')
        table = soup.find('table', id='sample_1')
        extracted_data = []
        if table:
            rows = table.find('tbody').find_all('tr')
            for row in rows:
                cells = row.find_all('td')
                if len(cells) == 2:
                    date = cells[0].text.strip()
                    link_tag = cells[1].find('a')
                    if link_tag:
                        title = link_tag.get('title', link_tag.text.strip())
                        link = link_tag.get('href')
                        if link and not link.startswith(('http://', 'https://')):
                            link = "https://www.sebi.gov.in" + link
                        extracted_data.append({"Date": date, "Title": title, "Link": link})
    except TimeoutException:
        logging.error(f"Timed out waiting for the circulars table to load on page {page_number}.")
        extracted_data = []
    finally:
        if driver: driver.quit()

    return pd.DataFrame(extracted_data)

# --- Function to scrape recent circulars across multiple pages ---
def scrape_recent_circulars(num_pages: int = 10) -> pd.DataFrame:
    """
    Scrapes circulars from the first `num_pages` of the SEBI website for local search.
    """
    if num_pages <= 0:
        logging.warning("Number of pages to scrape must be positive.")
        return pd.DataFrame()

    all_circulars_data = pd.DataFrame()
    driver = initialize_driver()
    if not driver:
        return pd.DataFrame()

    url = "https://www.sebi.gov.in/sebiweb/home/HomeAction.do?doListing=yes&sid=1&ssid=7&smid=0"
    driver.get(url)

    for page_idx in range(1, num_pages + 1):
        try:
            WebDriverWait(driver, 15).until(EC.presence_of_element_located((By.ID, 'sample_1')))
            soup = BeautifulSoup(driver.page_source, 'html.parser')
            table = soup.find('table', id='sample_1')
            if not table:
                logging.warning(f"Could not find table on page {page_idx}. Stopping multi-page scrape.")
                break
            rows = table.find('tbody').find_all('tr')
            page_data = []
            for row in rows:
                cells = row.find_all('td')
                if len(cells) == 2:
                    date = cells[0].text.strip()
                    link_tag = cells[1].find('a')
                    if link_tag:
                        title = link_tag.get('title', link_tag.text.strip())
                        link = link_tag.get('href')
                        if link and not link.startswith(('http://', 'https://')):
                            link = "https://www.sebi.gov.in" + link
                        page_data.append({"Date": date, "Title": title, "Link": link})
            all_circulars_data = pd.concat([all_circulars_data, pd.DataFrame(page_data)], ignore_index=True)

            if page_idx < num_pages:
                old_table_element = WebDriverWait(driver, 15).until(EC.presence_of_element_located((By.ID, 'sample_1')))
                next_button = WebDriverWait(driver, 5).until(EC.element_to_be_clickable((By.XPATH, "//a[@title='Next']")))
                driver.execute_script("arguments[0].click();", next_button)
                WebDriverWait(driver, 15).until(EC.staleness_of(old_table_element))
                WebDriverWait(driver, 15).until(EC.presence_of_element_located((By.ID, 'sample_1')))
        except (TimeoutException, NoSuchElementException, StaleElementReferenceException) as e:
            logging.error(f"Error on page {page_idx} during multi-page scrape: {e}")
            break
        except Exception as e:
            logging.error(f"An unexpected error occurred: {e}")
            break
    if driver: driver.quit()
    
    all_circulars_data.drop_duplicates(subset=['Link'], inplace=True)
    logging.info(f"Finished scraping. Total unique circulars scraped: {len(all_circulars_data)}")
    return all_circulars_data

# --- Function to get circular text from its link ---
def get_circular_text_from_link(link: str) -> str:
    """
    Navigates to a circular's link and extracts its main text content.
    """
    driver = None
    try:
        driver = initialize_driver()
        if not driver: return ""

        driver.get(link)
        WebDriverWait(driver, 15).until(EC.presence_of_element_located((By.TAG_NAME, 'body')))
        soup = BeautifulSoup(driver.page_source, 'html.parser')
        content_div = soup.find('div', class_='main_full')
        
        text = ""
        if content_div:
            paragraphs = content_div.find_all('p')
            text = "\n".join([p.get_text(strip=True) for p in paragraphs if p.get_text(strip=True)])
            if not text:
                text = content_div.get_text(separator='\n', strip=True)
        else:
            text = soup.body.get_text(separator='\n', strip=True)
        return text
    except Exception as e:
        logging.error(f"Error extracting text from {link}: {e}")
        return ""
    finally:
        if driver: driver.quit()

# --- Async function to summarize circular text using Gemini API ---
async def summarize_circular_text(circular_text: str, circular_link: str) -> str:
    """
    Summarizes the given circular text using the Gemini API.
    """
    if not circular_text.strip():
        return "Please provide text to summarize."

    prompt = (
        f"Provide a detailed and effective summary of the following SEBI circular. "
        f"The summary should cover all key aspects, new regulations, guidelines, important dates, "
        f"and affected stakeholders. Ensure the summary is coherent, professional, and suitable "
        f"for official communication. The summary must not exceed 1000 words.\n\n"
        f"Circular Text:\n{circular_text}"
    )

    chat_history = [{"role": "user", "parts": [{"text": prompt}]}]
    payload = {"contents": chat_history}
    api_key = os.getenv("Api_Key")
    api_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={api_key}"

    try:
        response = requests.post(api_url, headers={'Content-Type': 'application/json'}, data=json.dumps(payload))
        response.raise_for_status()
        result = response.json()
        if result.get('candidates') and len(result['candidates']) > 0 and \
           result['candidates'][0].get('content') and result['candidates'][0]['content'].get('parts') and \
           len(result['candidates'][0]['content']['parts']) > 0:
            summary_text = result['candidates'][0]['content']['parts'][0].get('text', 'No summary text found.')
            return f"{summary_text}\n\n[Original Circular Link]({circular_link})"
        else:
            logging.error(f"Gemini API response structure unexpected: {result}")
            return "Failed to get summary: Unexpected API response structure."
    except requests.exceptions.RequestException as e:
        logging.error(f"Error calling Gemini API: {e}")
        return f"An error occurred while summarizing: {e}"
    except json.JSONDecodeError as e:
        logging.error(f"Error decoding JSON response from Gemini API: {e}")
        return f"An error occurred while processing API response: {e}"
    except Exception as e:
        logging.error(f"An unexpected error occurred: {e}")
        return f"An unexpected error occurred: {e}"

# --- Async function to extract key terms using Gemini API ---
async def extract_key_terms_from_title(title: str) -> str:
    """
    Extracts comma-separated key terms from a circular title using the Gemini API.
    """
    if not title.strip():
        return "No title provided for key term extraction."

    prompt = (
        f"Extract comma-separated key terms from the following SEBI circular title. "
        f"Focus on the most important keywords that describe the subject matter. "
        f"For example, if the title is 'Framework for Short Selling', key terms could be 'Short Selling, Framework'."
        f"\n\nTitle: {title}"
        f"\n\nKey Terms:"
    )
    chat_history = [{"role": "user", "parts": [{"text": prompt}]}]
    payload = {"contents": chat_history}
    api_key = os.getenv("Api_Key")
    api_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={api_key}"

    try:
        response = requests.post(api_url, headers={'Content-Type': 'application/json'}, data=json.dumps(payload))
        response.raise_for_status()
        result = response.json()
        if result.get('candidates') and len(result['candidates']) > 0 and \
           result['candidates'][0].get('content') and result['candidates'][0]['content'].get('parts') and \
           len(result['candidates'][0]['content']['parts']) > 0:
            key_terms = result['candidates'][0]['content']['parts'][0].get('text', 'No key terms found.')
            return key_terms
        else:
            logging.error(f"Gemini API response structure unexpected for key term extraction: {result}")
            return "Failed to get key terms: Unexpected API response structure."
    except requests.exceptions.RequestException as e:
        logging.error(f"Error calling Gemini API for key term extraction: {e}")
        return f"An error occurred while extracting key terms: {e}"
    except json.JSONDecodeError as e:
        logging.error(f"Error decoding JSON response from Gemini API for key term extraction: {e}")
        return f"An error occurred while processing API response for key terms: {e}"
    except Exception as e:
        logging.error(f"An unexpected error occurred during key term extraction: {e}")
        return f"An unexpected error occurred during key term extraction: {e}"

# --- Function to find similar circulars locally ---
def find_similar_circulars_local(keywords_str: str, all_circulars_df: pd.DataFrame, original_title: str) -> pd.DataFrame:
    """
    Performs a local search within the scraped DataFrame for circulars whose titles
    contain any of the given keywords. Excludes the original circular.
    """
    if all_circulars_df.empty or not keywords_str.strip():
        return pd.DataFrame()

    keywords = [k.strip().lower() for k in keywords_str.split(',') if k.strip()]
    if not keywords:
        return pd.DataFrame()

    logging.info(f"Searching for similar circulars with keywords: {keywords}")
    
    # Create a regex pattern to match any of the keywords
    pattern = r'\b(?:' + '|'.join(re.escape(k) for k in keywords) + r')\b'

    # Filter the DataFrame based on the regex pattern
    similar_df = all_circulars_df[
        (all_circulars_df['Title'].str.lower().str.contains(pattern, na=False, regex=True)) &
        (all_circulars_df['Title'].str.strip() != original_title.strip())
    ].copy()

    # Sort by date (most recent first) and then by title
    similar_df['Date_Parsed'] = pd.to_datetime(similar_df['Date'], format='%d %b %Y', errors='coerce')
    similar_df.sort_values(by=['Date_Parsed', 'Title'], ascending=[False, True], inplace=True)
    similar_df.drop(columns=['Date_Parsed'], inplace=True, errors='ignore')

    logging.info(f"Found {len(similar_df)} similar circulars locally.")
    return similar_df

# --- Modified function to process a selected circular (main) ---
async def process_selected_circular(selected_title_with_date: str, extracted_df: pd.DataFrame, all_circulars_df_state: pd.DataFrame):
    """
    Processes the selected circular: extracts its text, summarizes it,
    and then finds similar circulars.
    """
    if not selected_title_with_date or extracted_df.empty:
        return "Please select a circular and ensure data is extracted first.", None, None

    try:
        parts = selected_title_with_date.split(' - ', 1)
        selected_date = parts[0].strip()
        selected_title = parts[1].strip()
    except IndexError:
        return "Invalid circular selection format. Please re-extract circulars.", None, None

    selected_row = extracted_df[(extracted_df['Title'] == selected_title) & (extracted_df['Date'] == selected_date)]
    if selected_row.empty:
        return "Selected circular not found in the extracted data. Please re-extract circulars.", None, None

    circular_link = selected_row['Link'].iloc[0]
    circular_text = get_circular_text_from_link(circular_link)
    if not circular_text.strip():
        return "Could not extract text from the circular link. The content might be a PDF or the page structure changed.", None, None

    summary = await summarize_circular_text(circular_text, circular_link)

    # Find Similar Circulars
    key_terms = await extract_key_terms_from_title(selected_title)
    similar_circulars_df = find_similar_circulars_local(key_terms, all_circulars_df_state, selected_title)

    similar_dropdown_choices = [f"{row['Date']} - {row['Title']}" for _, row in similar_circulars_df.iterrows()]
    status_msg = f"<p style='color:green;'>Found {len(similar_circulars_df)} similar circulars based on keywords: {key_terms}.</p>" if not similar_circulars_df.empty else "<p style='color:orange;'>No similar circulars found based on extracted keywords.</p>"

    return summary, similar_dropdown_choices, status_msg

# --- Function to process a selected similar circular ---
async def process_selected_similar_circular(selected_title_with_date: str, all_circulars_df: pd.DataFrame) -> str:
    """
    Processes the selected similar circular: extracts its text and summarizes it.
    """
    if not selected_title_with_date or all_circulars_df.empty:
        return "Please select a similar circular."

    try:
        parts = selected_title_with_date.split(' - ', 1)
        selected_date = parts[0].strip()
        selected_title = parts[1].strip()
    except IndexError:
        return "Invalid similar circular selection format."

    selected_row = all_circulars_df[(all_circulars_df['Title'] == selected_title) & (all_circulars_df['Date'] == selected_date)]
    if selected_row.empty:
        return "Selected similar circular not found in the pre-scraped data."

    circular_link = selected_row['Link'].iloc[0]
    circular_text = get_circular_text_from_link(circular_link)
    if not circular_text.strip():
        return "Could not extract text from the similar circular link. The content might be a PDF or the page structure changed."

    summary = await summarize_circular_text(circular_text, circular_link)
    return summary

# --- Streamlit UI Definition ---
st.set_page_config(page_title="SEBI Circulars Extractor & Summarizer", layout="wide")
st.title("SEBI Circulars Extractor & Summarizer")
st.markdown("---")

# --- Initialize session state variables ---
if 'extracted_df' not in st.session_state:
    st.session_state.extracted_df = pd.DataFrame()
if 'all_circulars_df' not in st.session_state:
    st.session_state.all_circulars_df = pd.DataFrame()
if 'similar_circulars_df' not in st.session_state:
    st.session_state.similar_circulars_df = pd.DataFrame()
if 'main_circular_summary' not in st.session_state:
    st.session_state.main_circular_summary = ""
if 'similar_circular_summary' not in st.session_state:
    st.session_state.similar_circular_summary = ""
if 'similar_circulars_status' not in st.session_state:
    st.session_state.similar_circulars_status = ""

# --- Section 1: Load Recent Circulars for Similarity Search ---
st.header("1. Load Recent Circulars for Similarity Search")
st.info("Loading recent circulars creates a local database for finding related documents.")
num_pages = st.number_input("Number of Pages to Scrape (1-108):", min_value=1, max_value=108, value=10)
if st.button("Load Recent Circulars"):
    with st.spinner("Scraping recent circulars..."):
        recent_df = scrape_recent_circulars(num_pages)
        st.session_state.all_circulars_df = recent_df
    st.success(f"Loaded {len(recent_df)} recent circulars.")
    st.markdown("---")

# --- Section 2: Extract Circulars from Specific Page ---
st.header("2. Extract Circulars from a Specific Page")
st.info("This extracts a specific page for you to choose a circular to summarize.")
page_number = st.number_input("Enter Page Number (1-108):", min_value=1, max_value=108, value=1)
if st.button("Extract Circulars from Page"):
    with st.spinner("Extracting circulars from selected page..."):
        extracted_df = extract_sebi_circulars_on_page(page_number)
        st.session_state.extracted_df = extracted_df
        # Reset other states that depend on this data
        st.session_state.main_circular_summary = ""
        st.session_state.similar_circulars_df = pd.DataFrame()
        st.session_state.similar_circular_summary = ""
        st.session_state.similar_circulars_status = ""
    if not extracted_df.empty:
        st.success(f"Extracted {len(extracted_df)} circulars from page {page_number}.")
    else:
        st.error("No circulars found or an error occurred.")
    st.markdown("---")

# --- Section 3: Select and Summarize a Circular ---
st.header("3. Select and Summarize a Circular")
if not st.session_state.extracted_df.empty:
    choices = [f"{row['Date']} - {row['Title']}" for _, row in st.session_state.extracted_df.iterrows()]
    selected_main = st.selectbox("Choose a circular to summarize:", choices, key='main_circular_select')

    if st.button("Summarize Selected Circular"):
        with st.spinner("Processing and summarizing circular..."):
            summary, similar_choices, status_msg = asyncio.run(
                process_selected_circular(
                    selected_main,
                    st.session_state.extracted_df,
                    st.session_state.all_circulars_df
                )
            )
        
        # Store the results in session state
        st.session_state.main_circular_summary = summary
        st.session_state.similar_circulars_status = status_msg
        
        # Recreate the similar circulars dataframe from the choices
        if similar_choices:
            similar_data = [
                {'Date': item.split(' - ')[0], 'Title': item.split(' - ', 1)[1]}
                for item in similar_choices
            ]
            st.session_state.similar_circulars_df = pd.DataFrame(similar_data)
        else:
            st.session_state.similar_circulars_df = pd.DataFrame()
        
        # Reset the similar summary when a new main circular is selected
        st.session_state.similar_circular_summary = ""
    
    # --- Display main summary if it exists in state ---
    if st.session_state.main_circular_summary:
        st.markdown("### Original Circular Summary")
        st.markdown(st.session_state.main_circular_summary, unsafe_allow_html=True)
    st.markdown("---")

# --- Section 4: Display and Summarize Similar Circulars ---
if not st.session_state.similar_circulars_df.empty:
    st.header("4. Explore Similar Circulars")
    st.markdown(st.session_state.similar_circulars_status, unsafe_allow_html=True)
    
    similar_choices = [f"{row['Date']} - {row['Title']}" for _, row in st.session_state.similar_circulars_df.iterrows()]
    selected_similar = st.selectbox("Choose a similar circular to summarize:", similar_choices, key='similar_circular_select')
    
    if st.button("Summarize Similar Circular"):
        with st.spinner("Summarizing similar circular..."):
            similar_summary = asyncio.run(
                process_selected_similar_circular(
                    selected_similar,
                    st.session_state.all_circulars_df
                )
            )
        st.session_state.similar_circular_summary = similar_summary

    # --- Display similar summary if it exists in state ---
    if st.session_state.similar_circular_summary:
        st.markdown("#### Similar Circular Summary")
        st.markdown(st.session_state.similar_circular_summary, unsafe_allow_html=True)
        
elif 'extracted_df' in st.session_state and not st.session_state.extracted_df.empty and st.session_state.main_circular_summary:
    # This ensures the status is shown even if no similar circulars were found
    st.header("4. Explore Similar Circulars")
    st.markdown(st.session_state.similar_circulars_status, unsafe_allow_html=True)
    st.markdown("---")

else:
    st.info("Please extract circulars from a specific page first to see this section.")