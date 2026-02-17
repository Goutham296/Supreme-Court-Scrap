import subprocess, sys
for pkg in ['playwright', 'beautifulsoup4', 'fpdf', 'flask']:
    subprocess.call([sys.executable, '-m', 'pip', 'install', pkg, '--break-system-packages'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
subprocess.call([sys.executable, '-m', 'playwright', 'install', 'chromium'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

import time, io, json
from playwright.sync_api import sync_playwright
from bs4 import BeautifulSoup
from fpdf import FPDF
from flask import Flask, request, send_file

app = Flask(__name__)

class PDF(FPDF):
    def header(self):
        self.set_font('Arial', 'B', 11)
        self.cell(0, 8, 'Supreme Court - Case Details', 0, 1, 'C')
        self.ln(2)
    def footer(self):
        self.set_y(-15)
        self.set_font('Arial', 'I', 7)
        self.cell(0, 10, f'Page {self.page_no()}', 0, 0, 'C')

def scrape(case_type, case_number, year):
    with sync_playwright() as p:
        b = p.chromium.launch(headless=False)
        context = b.new_context(viewport={'width': 1280, 'height': 1024})
        page = context.new_page()
        
        try:
            page.goto("https://www.sci.gov.in/case-status-case-no/")
            page.select_option("#case_type", label=case_type)
            page.fill("#case_no", str(case_number))
            page.select_option("#year", label=str(year))
            
            print("Waiting for CAPTCHA...")
            for _ in range(30):
                try:
                    if page.locator("#siwp_captcha_value_0").input_value():
                        break
                except:
                    pass
                time.sleep(1)
            
            page.click("input[type='submit']")
            time.sleep(2)
            page.click("table a:has-text('View')")
            time.sleep(3)
            
            print("\nExpanding sections individually and waiting for data...\n")
            
            # Dynamically find all accordion headers to ensure every plus icon is visited
            accordion_headers = page.locator("tr.caseDetailsTabHeading")
            count = accordion_headers.count()
            print(f"Found {count} expandable sections.")
            
            for i in range(count):
                try:
                    header = accordion_headers.nth(i)
                    tab_name = header.get_attribute("data-tab-name")
                    section_label = tab_name if tab_name else f"Section {i+1}"
                    
                    button = header.locator("button")
                    if button.count() == 0:
                        continue
                    
                    # Scroll into view to ensure visibility
                    button.first.scroll_into_view_if_needed()
                    time.sleep(0.5)
                    
                    # Check if already expanded
                    if button.get_attribute("aria-expanded") == "true":
                        print(f"✓ {section_label} already expanded")
                        continue

                    print(f"→ {section_label}...", end=" ")
                    
                    # Click button
                    button.first.click(force=True)
                    
                    # Wait for the specific tbody associated with this tab using relative locator
                    # This finds the ancestor table of the header, then finds the visible tbody inside it
                    target_tbody = header.locator("xpath=ancestor::table").locator("tbody:not(.hide)")
                    
                    try:
                        # Wait for tbody to NOT have hide class
                        target_tbody.wait_for(state="visible", timeout=5000)
                        
                        # Wait for at least one TR to appear in tbody
                        target_tbody.locator("tr").first.wait_for(timeout=2000)
                        
                        # Count rows
                        row_count = target_tbody.locator("tr").count()
                        print(f"✓ {row_count} rows")
                        
                    except:
                        print("✗ timeout (data might be loaded but hidden)")
                    
                    time.sleep(1.0)
                    
                except Exception as e:
                    print(f"✗ error processing section {i}: {e}")
            
            print("\nExtracting HTML...")
            full_html = page.content()
            
            return {'html': full_html, 'status': 'ok'}
            
        except Exception as e:
            return {'error': str(e), 'status': 'error'}
        finally:
            b.close()

def parse(html):
    soup = BeautifulSoup(html, 'html.parser')
    data = {}
    
    all_tables = soup.find_all('table', class_='caseDetailsTable')
    
    for idx, table in enumerate(all_tables):
        section_name = None
        
        # Try to get name from data-tab-name in thead first (more accurate)
        thead = table.find('thead')
        if thead:
            heading_row = thead.find('tr', class_='caseDetailsTabHeading')
            if heading_row and heading_row.get('data-tab-name'):
                section_name = heading_row['data-tab-name'].replace('_', ' ').title()

        if not section_name:
            table_classes = table.get('class', [])
            for cls in table_classes:
                if cls not in ['caseDetailsTable', 'no-responsive']:
                    section_name = cls.replace('_', ' ').title()
                    break
        
        if not section_name:
            section_name = f"Table {idx+1}"
        
        tbody = table.find('tbody')
        if not tbody:
            continue
        
        # Logic to handle nested tables (common in this site for expanded data)
        nested_tables = tbody.find_all('table')
        valid_nested = [nt for nt in nested_tables if nt.find('thead')]
        
        if valid_nested:
            for i, nt in enumerate(valid_nested):
                # Avoid double scraping: if a table contains other tables, it's likely a layout table
                if nt.find('table'):
                    continue

                # Fix: listing_dates uses 'td' in thead, not 'th'
                headers = [cell.get_text(strip=True) for cell in nt.find('thead').find_all(['th', 'td'])]
                nt_rows = nt.find_all('tr')
                table_data = []
                for row in nt_rows:
                    cols = row.find_all(['td', 'th'])
                    row_dict = {}
                    for j, h in enumerate(headers):
                        if j < len(cols):
                            val = cols[j].get_text(strip=True)
                            if val:
                                row_dict[h] = val
                    if row_dict:
                        table_data.append(row_dict)
                
                if table_data:
                    key = section_name
                    # Try to find a label for this table (e.g. for Interlocutory Applications)
                    try:
                        # Traverse up: table -> td -> tr. Previous sibling tr might have the label.
                        parent_tr = nt.find_parent('tr')
                        if parent_tr:
                            prev_tr = parent_tr.find_previous_sibling('tr')
                            if prev_tr:
                                label_text = prev_tr.get_text(strip=True)
                                if label_text and len(label_text) < 100: 
                                    key = f"{section_name} - {label_text}"
                    except:
                        pass

                    if key == section_name and len(valid_nested) > 1:
                        if i > 0:
                            key = f"{section_name} {i+1}"
                    data[key] = table_data
            continue

        # Check for "No records found" text (only if no nested tables were processed)
        text_content = tbody.get_text(strip=True)
        if "no record" in text_content.lower() or "no data" in text_content.lower():
             data[section_name] = [{"Status": "No records found"}]
             continue

        # Main table logic (if no nested tables)
        rows = tbody.find_all('tr')
        if not rows:
            continue
            
        headers = []
        thead = table.find('thead')
        if thead:
            for tr in thead.find_all('tr'):
                if 'TabHeading' in str(tr.get('class', [])):
                    continue
                ths = tr.find_all('th')
                temp = [th.get_text(strip=True) for th in ths if th.get_text(strip=True)]
                if len(temp) > 1:
                    headers = temp
                    break
        
        if headers and len(headers) >= 2:
            table_data = []
            for row in rows:
                cols = row.find_all(['td', 'th'])
                row_dict = {}
                for i, h in enumerate(headers):
                    if i < len(cols):
                        val = cols[i].get_text(strip=True)
                        if val and val not in ['View', 'Search', 'Download']:
                            row_dict[h] = val
                if row_dict:
                    table_data.append(row_dict)
            if table_data:
                data[section_name] = table_data
        else:
            kv = {}
            list_data = []
            for row in rows:
                cols = row.find_all(['td', 'th'])
                if len(cols) == 2:
                    k = cols[0].get_text(strip=True).replace(':', '').strip()
                    v = cols[1].get_text(strip=True)
                    if k and v:
                        kv[k] = v
                elif len(cols) == 1:
                    val = cols[0].get_text(strip=True)
                    if val:
                        list_data.append({"Details": val})
            if kv:
                data[section_name] = kv
            elif list_data:
                data[section_name] = list_data
    
    print(f"\nExtracted {len(data)} sections")
    return data

def make_pdf(data):
    pdf = PDF()
    pdf.add_page()
    
    if not data:
        pdf.set_font("Arial", 'B', 12)
        pdf.cell(0, 10, "NO DATA EXTRACTED", 0, 1, 'C')
        return io.BytesIO(pdf.output(dest='S').encode('latin-1'))
    
    for section, content in data.items():
        if pdf.get_y() > 260:
            pdf.add_page()
        
        pdf.set_font("Arial", 'B', 10)
        pdf.set_fill_color(200, 220, 255)
        s = str(section).encode('latin-1', 'replace').decode('latin-1')
        pdf.cell(0, 6, s, 1, 1, 'L', fill=True)
        pdf.ln(1)
        
        if isinstance(content, dict) and all(isinstance(v, str) for v in content.values()):
            pdf.set_font("Arial", size=9)
            for k, v in content.items():
                if pdf.get_y() > 270:
                    pdf.add_page()
                sk = str(k).encode('latin-1', 'replace').decode('latin-1')
                sv = str(v).encode('latin-1', 'replace').decode('latin-1')
                
                x, y = pdf.get_x(), pdf.get_y()
                pdf.set_font("Arial", 'B', 9)
                pdf.multi_cell(50, 5, sk, 0, 'L')
                y1 = pdf.get_y()
                pdf.set_xy(x + 50, y)
                pdf.set_font("Arial", size=9)
                pdf.multi_cell(140, 5, sv, 0, 'L')
                y2 = pdf.get_y()
                h = max(y1, y2) - y
                pdf.rect(x, y, 50, h)
                pdf.rect(x + 50, y, 140, h)
                pdf.set_xy(x, y + h)
        
        elif isinstance(content, list) and content and isinstance(content[0], dict):
            headers = list(content[0].keys())
            n = len(headers)
            if n == 0: continue
            
            # Dynamic column width (Equal width for now)
            page_width = 190
            col_w = page_width / n
            
            # Adjust font size based on column count for Grid View
            if n <= 5:
                font_size = 8
            elif n <= 10:
                font_size = 6
            else:
                font_size = 5
            
            pdf.set_font("Arial", 'B', font_size)
            pdf.set_fill_color(245, 245, 245)
            
            # Draw Header
            x_start = pdf.get_x()
            y_start = pdf.get_y()
            
            # Check page break for header
            if y_start > 270:
                pdf.add_page()
                y_start = pdf.get_y()
                x_start = pdf.get_x()
            
            max_h = 0
            for i, h in enumerate(headers):
                sh = str(h).encode('latin-1', 'replace').decode('latin-1')
                pdf.set_xy(x_start + i * col_w, y_start)
                pdf.multi_cell(col_w, 4, sh, 1, 'C', fill=True)
                if pdf.get_y() - y_start > max_h:
                    max_h = pdf.get_y() - y_start
            
            pdf.set_y(y_start + max_h)
            
            pdf.set_font("Arial", size=font_size)
            for row in content:
                y_curr = pdf.get_y()
                x_curr = pdf.get_x()
                
                # Estimate height to check for page break (approximate)
                est_max_h = 0
                for h in headers:
                    v = str(row.get(h, ""))
                    lines = max(1, len(v) / (col_w * 0.4)) # Rough estimate of chars per line
                    est_max_h = max(est_max_h, lines * 4)
                
                if y_curr + est_max_h > 275:
                    pdf.add_page()
                    y_curr = pdf.get_y()
                    x_curr = pdf.get_x()
                
                # Draw text and find actual max height
                row_max_y = y_curr
                for i, h in enumerate(headers):
                    v = str(row.get(h, "")).encode('latin-1', 'replace').decode('latin-1')
                    pdf.set_xy(x_curr + i * col_w, y_curr)
                    pdf.multi_cell(col_w, 4, v, 0, 'L')
                    if pdf.get_y() > row_max_y:
                        row_max_y = pdf.get_y()
                
                # Draw borders based on actual max height
                row_height = row_max_y - y_curr
                for i in range(n):
                    pdf.rect(x_curr + i * col_w, y_curr, col_w, row_height)
                
                pdf.set_y(row_max_y)
        
        pdf.ln(2)
    
    return io.BytesIO(pdf.output(dest='S').encode('latin-1'))

@app.route('/scrape-case', methods=['POST'])
def api():
    d = request.get_json()
    result = scrape(d.get('case_type', 'CRIMINAL APPEAL'), d.get('case_number', '789'), d.get('year', '2021'))
    if result['status'] == 'error':
        return {'error': result['error']}, 500
    parsed = parse(result['html'])
    pdf = make_pdf(parsed)
    return send_file(pdf, as_attachment=True, download_name=f"case_{d.get('case_number')}_{d.get('year')}.pdf", mimetype='application/pdf')

if __name__ == '__main__':
    print("Supreme Court Scraper - http://localhost:5000")
    app.run(host='0.0.0.0', port=5000, debug=True)