from flask import Flask, render_template, request, jsonify
import os

app = Flask(__name__)

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/data', methods=['GET', 'POST'])
def handle_data():
    if request.method == 'POST':
        # 接收前端傳來的資料或觸發同步
        data = request.json
        return jsonify({"status": "success", "message": "資料已同步", "data": data})
    return jsonify({"status": "success", "message": "連線正常"})

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 10000))
    app.run(host='0.0.0.0', port=port)
