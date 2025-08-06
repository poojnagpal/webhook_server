#!/usr/bin/env python3
"""
Local Webhook Server for Verification Codes
Run this on your local machine to receive verification codes
"""

from flask import Flask, request, jsonify
import re
import json
import threading
import time
from datetime import datetime

app = Flask(__name__)

class CodeStorage:
    def __init__(self):
        self.codes = []
        self.lock = threading.Lock()
        
    def add_code(self, code, source_data):
        with self.lock:
            entry = {
                'code': code,
                'timestamp': datetime.now().isoformat(),
                'source': source_data
            }
            self.codes.append(entry)
            print(f"🔑 NEW CODE RECEIVED: {code}")
            return entry
    
    def get_latest(self):
        with self.lock:
            return self.codes[-1] if self.codes else None
    
    def get_all(self):
        with self.lock:
            return self.codes.copy()

# Global storage
storage = CodeStorage()

def extract_codes(text):
    """Extract verification codes from text"""
    patterns = [
        r'\b(\d{4,8})\b',  # 4-8 digit numbers
        r'code[:\s]+(\d{4,8})',
        r'verification[:\s]+(\d{4,8})',
        r'your code is[:\s]*(\d{4,8})',
    ]
    
    codes = []
    for pattern in patterns:
        matches = re.finditer(pattern, text, re.IGNORECASE)
        for match in matches:
            code = match.group(1) if match.groups() else match.group()
            if code and 4 <= len(code) <= 8 and code.isdigit():
                codes.append(code)
    
    return list(set(codes))  # Remove duplicates

@app.route('/webhook', methods=['POST'])
def webhook():
    """Main webhook endpoint - handles JSON payloads"""
    try:
        data = request.get_json() or {}
        print(f"📨 JSON Webhook received: {data}")
        
        # Extract all text from the payload
        text_parts = []
        
        def extract_text(obj):
            if isinstance(obj, dict):
                for key, value in obj.items():
                    extract_text(value)
            elif isinstance(obj, list):
                for item in obj:
                    extract_text(item)
            elif isinstance(obj, str):
                text_parts.append(obj)
        
        extract_text(data)
        all_text = ' '.join(text_parts)
        
        # Find verification codes
        codes = extract_codes(all_text)
        
        results = []
        for code in codes:
            result = storage.add_code(code, data)
            results.append(result)
        
        return jsonify({
            'status': 'success',
            'codes_found': len(codes),
            'codes': codes,
            'message': f'Processed {len(codes)} verification codes'
        })
        
    except Exception as e:
        print(f"❌ Webhook error: {e}")
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/mailgun', methods=['POST'])
def mailgun_webhook():
    """Mailgun-specific webhook endpoint - handles form data"""
    try:
        # Mailgun sends form data
        subject = request.form.get('subject', '')
        body = request.form.get('body-plain', '')
        sender = request.form.get('sender', '')
        recipient = request.form.get('recipient', '')
        
        print(f"📧 Mailgun email received:")
        print(f"   From: {sender}")
        print(f"   To: {recipient}")
        print(f"   Subject: {subject}")
        
        # Extract verification codes
        all_text = f"{subject} {body}"
        codes = extract_codes(all_text)
        
        results = []
        for code in codes:
            result = storage.add_code(code, {
                'subject': subject,
                'sender': sender,
                'recipient': recipient,
                'body': body[:200] + "..." if len(body) > 200 else body,
                'source': 'mailgun'
            })
            results.append(result)
        
        return 'OK'  # Mailgun expects simple response
        
    except Exception as e:
        print(f"❌ Mailgun webhook error: {e}")
        return 'ERROR', 500

@app.route('/sendgrid', methods=['POST'])
def sendgrid_webhook():
    """SendGrid inbound parse webhook"""
    try:
        # SendGrid sends form data
        subject = request.form.get('subject', '')
        text = request.form.get('text', '')
        sender = request.form.get('from', '')
        
        print(f"📧 SendGrid email received:")
        print(f"   From: {sender}")
        print(f"   Subject: {subject}")
        
        # Extract verification codes
        all_text = f"{subject} {text}"
        codes = extract_codes(all_text)
        
        results = []
        for code in codes:
            result = storage.add_code(code, {
                'subject': subject,
                'sender': sender,
                'body': text[:200] + "..." if len(text) > 200 else text,
                'source': 'sendgrid'
            })
            results.append(result)
        
        return 'OK'
        
    except Exception as e:
        print(f"❌ SendGrid webhook error: {e}")
        return 'ERROR', 500

@app.route('/latest', methods=['GET'])
def get_latest():
    """Get the latest verification code"""
    latest = storage.get_latest()
    if latest:
        return jsonify({
            'status': 'success',
            'code': latest['code'],
            'timestamp': latest['timestamp']
        })
    else:
        return jsonify({
            'status': 'no_codes',
            'message': 'No codes received yet'
        }), 404

@app.route('/codes', methods=['GET'])
def get_codes():
    """Get all received codes"""
    codes = storage.get_all()
    return jsonify({
        'status': 'success',
        'total': len(codes),
        'codes': codes
    })

@app.route('/wait-for-code', methods=['GET'])
def wait_for_code():
    """Wait for a new code (polling endpoint)"""
    timeout = int(request.args.get('timeout', 30))  # Default 30 seconds
    start_time = time.time()
    initial_count = len(storage.get_all())
    
    while time.time() - start_time < timeout:
        current_codes = storage.get_all()
        if len(current_codes) > initial_count:
            # New code received
            latest = current_codes[-1]
            return jsonify({
                'status': 'success',
                'code': latest['code'],
                'timestamp': latest['timestamp']
            })
        time.sleep(0.5)  # Check every 500ms
    
    return jsonify({
        'status': 'timeout',
        'message': f'No new codes received in {timeout} seconds'
    }), 408

@app.route('/health', methods=['GET'])
def health():
    """Health check endpoint"""
    return jsonify({
        'status': 'healthy',
        'uptime': time.time(),
        'codes_received': len(storage.get_all())
    })

if __name__ == '__main__':
    print("🚀 Starting verification code webhook server...")
    print("📡 Endpoints available:")
    print("   POST /webhook        - Receive codes")
    print("   GET  /latest         - Get latest code")
    print("   GET  /codes          - Get all codes")
    print("   GET  /wait-for-code  - Wait for new code")
    print("   GET  /health         - Health check")
    print()
    print("🔗 Webhook URL: http://localhost:5001/webhook")
    print("📱 Latest code: http://localhost:5001/latest")
    
    app.run(host='0.0.0.0', port=5001, debug=False)