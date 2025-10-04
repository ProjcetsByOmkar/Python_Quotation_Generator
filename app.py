from flask import Flask, request, send_file, render_template
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from datetime import datetime
import io
import textwrap
import webbrowser
import threading
from reportlab.lib.utils import ImageReader
import os

app = Flask(__name__)

# === Utility: Page Border ===
def draw_border(c, width, height, margin):
    c.setLineWidth(1)
    c.rect(margin, margin, width - 2 * margin, height - 2 * margin)
    
def draw_logo(c, margin, height):
    try:
        img_path = os.path.join(os.getcwd(), "Doc.jpg")  # make sure Doc.jpg is in the same folder
        logo = ImageReader(img_path)
        # Scale image roughly to match 16pt text height (~20 px)
        img_width = 80
        img_height = 20
        c.drawImage(logo, margin + 10, height - 60, width=img_width, height=img_height, mask='auto')
    except Exception as e:
        # Fallback if image is missing
        c.setFont("Helvetica-Bold", 16)
        c.drawString(margin + 10, height - 50, "Tukai (Logo Missing)")

# === Utility: Page Break Handler ===
def check_page_space(c, y, line_height, margin, width, height, draw_table_header=None, font=("Helvetica", 10)):
    """If y is too low, start a new page with border and optional table header."""
    if y < margin + 50:  # reserve bottom space
        c.showPage()
        draw_border(c, width, height, margin)
        c.setFont(*font)  # reset font after page break
        y = height - margin - 50
        if draw_table_header:
            y = draw_table_header(c, y)  # redraw header if inside table
    return y

# === PDF Generation Logic ===
def generate_pdf_bytes(data):
    buffer = io.BytesIO()
    width, height = A4
    margin = 30
    content_width = width - 2 * margin

    c = canvas.Canvas(buffer, pagesize=A4)
    draw_border(c, width, height, margin)

    # Header
    # Header (Logo)
    draw_logo(c, margin, height)

    # Quotation Ref No and Date
    c.setFont("Helvetica-Bold", 10)
    ref_y = height - 70
    c.drawString(margin + 10, ref_y, f"QUOTATION REF NO: {data['quotation_ref_no']}")
    c.drawRightString(width - margin - 10, ref_y, f"Dated : {data['date']}")

    # To block
    c.setFont("Helvetica-Bold", 11)
    to_text = c.beginText(margin + 10, height - 100)
    to_text.textLines(f"To,\n{data['to_person']}\n{data['to_location']}")
    c.drawText(to_text)

    # Subject with wrapping
    subject_label = "Subject :"
    subject_x = margin + 10
    subject_y = height - 150
    label_width = 60
    c.setFont("Helvetica-Bold", 11)
    c.drawString(subject_x, subject_y, subject_label)

    text_width = content_width - label_width - 20
    c.setFont("Helvetica", 11)
    wrapped_subject = textwrap.wrap(data['subject'], width=90)
    for i, line in enumerate(wrapped_subject):
        c.drawString(subject_x + label_width, subject_y - (i * 14), line)

    # Letter body wrapped
    body_x = margin + 10
    body_start_y = subject_y - (len(wrapped_subject) * 14) - 20
    body_y = body_start_y
    line_height = 14
    c.setFont("Helvetica", 10)

    lines = []
    for paragraph in data['body'].split("\n"):
        wrapped = textwrap.wrap(paragraph, width=95)
        lines.extend(wrapped if wrapped else [""])

    for line in lines:
        body_y = check_page_space(c, body_y, line_height, margin, width, height, font=("Helvetica", 10))
        c.drawString(body_x, body_y, line)
        body_y -= line_height

    # === Table Setup ===
    table_left = margin + 10
    col_widths = [40, 230, 50, 90, 90]
    table_width = sum(col_widths)
    row_height = 20

    # Totals
    total_amount = sum(item['qty'] * item['price'] for item in data['items'])
    gst = total_amount * 0.18
    net_total = total_amount + gst

    # Table header drawer
    def draw_table_header(c, y):
        c.setFillGray(0.90)
        c.rect(table_left, y, table_width, row_height, stroke=1, fill=1)
        c.setFillColorRGB(0, 0, 0)
        headers = ["S.No", "Scope of supply", "Qty", "Unit Price", "Amount INR"]
        x = table_left
        c.setFont("Helvetica-Bold", 10)
        for i, header in enumerate(headers):
            c.drawString(x + 2, y + 5, header)
            x += col_widths[i]
        c.setFont("Helvetica", 10)
        return y - row_height

    # Start table
    y = body_y - 40
    y = draw_table_header(c, y)

    # Table rows
    for idx, item in enumerate(data['items'], start=1):
        y = check_page_space(c, y, row_height, margin, width, height, draw_table_header, font=("Helvetica", 10))
        x = table_left
        values = [
            str(idx),
            item['name'],
            str(item['qty']),
            f"{item['price']:,.2f}",
            f"{item['qty'] * item['price']:,.2f}"
        ]
        for j, val in enumerate(values):
            c.drawString(x + 2, y + 5, val)
            x += col_widths[j]
        # row border
        c.line(table_left, y, table_left + table_width, y)
        y -= row_height

    # Totals
    totals = [
        ("Total Price Rs.", f"{total_amount:,.2f}"),
        ("GST 18%", f"{gst:,.2f}"),
        ("Net Total Rs.", f"{net_total:,.2f}")
    ]
    for label, value in totals:
        y = check_page_space(c, y, row_height, margin, width, height, draw_table_header, font=("Helvetica", 10))
        c.drawRightString(table_left + table_width - col_widths[-1] - 10, y + 5, label)
        c.drawRightString(table_left + table_width - 5, y + 5, value)
        c.line(table_left, y, table_left + table_width, y)
        y -= row_height

        # Final bottom border
    c.line(table_left, y, table_left + table_width, y)

    # Vertical column lines
    x = table_left
    table_bottom = y
    table_top = body_y - 40
    for w in col_widths:
        c.line(x, table_top, x, table_bottom)
        x += w
    c.line(table_left + table_width, table_top, table_left + table_width, table_bottom)

    # === Move Terms to Next Page ===
    c.showPage()
    draw_border(c, width, height, margin)
    c.setFont("Helvetica", 9)

    terms = """
    
Price Basis: 

The above prices are Ex. Warehouse price and inclusive of GST 18%. Transportation cost to your account at actual.


Payment Terms: 

Breaker Ex Stock: 100% Advance against Proforma Invoice.


Delivery: Ex Stock Breaker: 

Breaker shall be dispatched within 7-10 days from effective date of Purchase Order and payment realization.Transportation period 
additional.


Installation: 

Our engineers/representatives would provide you with installation Free of cost. However, you need to provide us with Welding set, 
Tools & Tackles, One Operator, one welder and a helper.


Warranty: 

Applicable as per DandA Breakers Standard warranty terms & conditions. Enclosed terms & conditions. 
(1000 Hrs or 6 Month whichever applicable first).

Wearout Parts, Electrical parts, Seals are not covered under warranty.
""".strip().splitlines()

    y_position = height - margin - 50
    line_height = 12
    for line in terms:
        y_position = check_page_space(c, y_position, line_height, margin, width, height, font=("Helvetica", 9))
        c.drawString(margin + 10, y_position, line)
        y_position -= line_height


    c.save()
    buffer.seek(0)
    return buffer

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/generate_pdf', methods=['POST'])
def generate_pdf_endpoint():
    try:
        data = request.get_json()

        # Validate required fields
        required_fields = ['quotation_ref_no', 'subject', 'to_person', 'to_location', 'body', 'items']
        for field in required_fields:
            if field not in data or not data[field]:
                return f"Missing or empty field: {field}", 400

        # Ensure numeric conversion for items
        cleaned_items = []
        for item in data['items']:
            qty = int(item.get('qty', 0))
            price = float(item.get('price', 0))
            name = item.get('name', '').strip()
            if not name or qty <= 0 or price < 0:
                return "Invalid item data", 400
            cleaned_items.append({"name": name, "qty": qty, "price": price})
        data['items'] = cleaned_items

        if not data.get('date'):
            data['date'] = datetime.today().strftime("%d/%m/%Y")
        if not data.get('filename'):
            data['filename'] = 'Quotation'

        pdf_buffer = generate_pdf_bytes(data)
        return send_file(
            pdf_buffer,
            mimetype='application/pdf',
            as_attachment=True,
            download_name=f"{data['filename'].strip() or 'Quotation'}.pdf"
        )
    except Exception as e:
        return f"Server Error: {str(e)}", 500

# === Auto-open browser ===
def open_browser():
    webbrowser.open("http://127.0.0.1:5000")

if __name__ == '__main__':
    threading.Timer(1.5, open_browser).start()
    app.run(host="0.0.0.0", port=5000, debug=False, use_reloader=False)
