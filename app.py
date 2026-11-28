import os, csv, io, json
from datetime import date, datetime
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify, Response
from werkzeug.security import generate_password_hash, check_password_hash
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'change-this-secret-before-production')
DATABASE_URL = os.environ.get('DATABASE_URL', 'sqlite:///expenses.db')
if DATABASE_URL.startswith('postgres://'):
    DATABASE_URL = DATABASE_URL.replace('postgres://', 'postgresql://', 1)
engine = create_engine(DATABASE_URL, pool_pre_ping=True)

# Schema uses portable SQL. PostgreSQL and SQLite are supported.
pk = 'SERIAL PRIMARY KEY' if engine.dialect.name == 'postgresql' else 'INTEGER PRIMARY KEY'
with engine.begin() as conn:
    conn.execute(text(f'''CREATE TABLE IF NOT EXISTS users (
        id {pk}, username VARCHAR(80) UNIQUE NOT NULL,
        email VARCHAR(255) UNIQUE NOT NULL, password_hash TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)'''))
    conn.execute(text(f'''CREATE TABLE IF NOT EXISTS expenses (
        id {pk}, user_id INTEGER NOT NULL, amount REAL NOT NULL,
        description TEXT NOT NULL, category VARCHAR(80) NOT NULL,
        expense_date DATE NOT NULL, payment_method VARCHAR(80) DEFAULT 'Other',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)'''))
    conn.execute(text(f'''CREATE TABLE IF NOT EXISTS budgets (
        id {pk}, user_id INTEGER NOT NULL, month VARCHAR(7) NOT NULL,
        category VARCHAR(80) NOT NULL, amount REAL NOT NULL,
        UNIQUE(user_id, month, category))'''))
    conn.execute(text(f'''CREATE TABLE IF NOT EXISTS income (
        id {pk}, user_id INTEGER NOT NULL, amount REAL NOT NULL,
        description TEXT NOT NULL, income_date DATE NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)'''))

# SQLite auto-increment compatibility: INTEGER PRIMARY KEY works; PostgreSQL generates sequence IDs.

CATEGORIES = ['Food','Transport','Shopping','Bills','Entertainment','Health','Education','Travel','Groceries','Other']
METHODS = ['UPI','Cash','Card','Bank Transfer','Other']

def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get('user_id'): return redirect(url_for('login'))
        return fn(*args, **kwargs)
    return wrapper

def classify(description):
    d=description.lower()
    rules={'Food':['food','restaurant','cafe','coffee','pizza','burger','lunch','dinner','breakfast'],
           'Transport':['petrol','fuel','bus','cab','taxi','metro','train','auto'],
           'Shopping':['shopping','clothes','dress','shoes','amazon','flipkart'],
           'Bills':['electricity','bill','recharge','internet','wifi','rent'],
           'Entertainment':['movie','cinema','netflix','game','concert'],
           'Health':['medicine','doctor','hospital','health','pharmacy'],
           'Education':['book','course','college','fee','education'],
           'Travel':['hotel','flight','trip','travel'],
           'Groceries':['grocery','groceries','vegetable','milk','fruit']}
    for cat, words in rules.items():
        if any(w in d for w in words): return cat
    return 'Other'

def query_all(sql, params=None):
    with engine.begin() as conn:
        return [dict(r._mapping) for r in conn.execute(text(sql), params or {})]

def query_one(sql, params=None):
    rows=query_all(sql,params)
    return rows[0] if rows else None

def user_id(): return session['user_id']

def month_now(): return date.today().strftime('%Y-%m')

def get_expenses(uid, month=None):
    if month:
        return query_all('SELECT * FROM expenses WHERE user_id=:uid AND substr(CAST(expense_date AS TEXT),1,7)=:m ORDER BY expense_date DESC,id DESC', {'uid':uid,'m':month})
    return query_all('SELECT * FROM expenses WHERE user_id=:uid ORDER BY expense_date DESC,id DESC', {'uid':uid})

def summary_data(uid, month):
    current=get_expenses(uid,month)
    all_rows=get_expenses(uid)
    total=sum(float(x['amount']) for x in current)
    alltotal=sum(float(x['amount']) for x in all_rows)
    breakdown={}
    for e in current: breakdown[e['category']]=breakdown.get(e['category'],0)+float(e['amount'])
    incomes=query_all('SELECT * FROM income WHERE user_id=:uid AND substr(CAST(income_date AS TEXT),1,7)=:m',{'uid':uid,'m':month})
    income_total=sum(float(x['amount']) for x in incomes)
    return {'month_total':total,'count':len(current),'all_total':alltotal,'breakdown':breakdown,'income_total':income_total,'balance':income_total-total,'current':current,'all':all_rows}

def insights(uid, month):
    s=summary_data(uid,month); b=s['breakdown']; total=s['month_total']
    if not b: return ['Add expenses to generate personalized insights.']
    top=max(b,key=b.get); percent=(b[top]/total*100) if total else 0
    tips=[f'{top} is your largest category at {percent:.1f}% of this month\'s recorded spending.']
    if total: tips.append('Try setting category limits and reviewing recurring expenses to find savings opportunities.')
    if s['income_total']>0: tips.append(f'Your recorded income minus expenses this month is ₹{s["balance"]:,.2f}.')
    tips.append('Insights are based only on the records you entered; they are guidance, not financial advice.')
    return tips

@app.route('/')
def index():
    if not session.get('user_id'): return redirect(url_for('login'))
    return redirect(url_for('dashboard'))

@app.route('/register', methods=['GET','POST'])
def register():
    if request.method=='POST':
        username=request.form.get('username','').strip(); email=request.form.get('email','').strip().lower(); pw=request.form.get('password','')
        if not username or not email or len(pw)<8:
            flash('Enter a username, valid email and password of at least 8 characters.','error'); return render_template('auth.html',mode='register')
        try:
            with engine.begin() as conn:
                conn.execute(text('INSERT INTO users(username,email,password_hash) VALUES(:u,:e,:p)'),{'u':username,'e':email,'p':generate_password_hash(pw)})
            flash('Account created. Please sign in.','success'); return redirect(url_for('login'))
        except SQLAlchemyError:
            flash('Username or email already exists.','error')
    return render_template('auth.html',mode='register')

@app.route('/login', methods=['GET','POST'])
def login():
    if request.method=='POST':
        ident=request.form.get('identity','').strip().lower(); pw=request.form.get('password','')
        u=query_one('SELECT * FROM users WHERE lower(username)=:i OR lower(email)=:i',{'i':ident})
        if u and check_password_hash(u['password_hash'],pw):
            session.clear(); session['user_id']=u['id']; session['username']=u['username']; return redirect(url_for('dashboard'))
        flash('Invalid username/email or password.','error')
    return render_template('auth.html',mode='login')

@app.route('/logout')
def logout(): session.clear(); return redirect(url_for('login'))

@app.route('/dashboard')
@login_required
def dashboard():
    m=request.args.get('month',month_now())
    s=summary_data(user_id(),m); budget_rows=query_all('SELECT * FROM budgets WHERE user_id=:u AND month=:m',{'u':user_id(),'m':m})
    budgets={x['category']:float(x['amount']) for x in budget_rows}
    cats=sorted(s['breakdown'])
    alert_list=[]
    for c,amt in s['breakdown'].items():
        if c in budgets and budgets[c]>0 and amt>=budgets[c]: alert_list.append(f'{c}: budget exceeded or reached (₹{amt:,.2f} / ₹{budgets[c]:,.2f})')
        elif c in budgets and budgets[c]>0 and amt>=budgets[c]*.8: alert_list.append(f'{c}: you have used 80% or more of your budget.')
    return render_template('dashboard.html',s=s,month=m,budgets=budgets,categories=CATEGORIES,methods=METHODS,alerts=alert_list,insights=insights(user_id(),m),username=session.get('username'))

@app.route('/expense',methods=['POST'])
@login_required
def add_expense():
    try:
        amount=float(request.form.get('amount','0')); desc=request.form.get('description','').strip(); d=request.form.get('expense_date') or date.today().isoformat(); method=request.form.get('payment_method','Other'); cat=request.form.get('category','Auto')
        if amount<=0 or not desc: raise ValueError()
        if cat in ('','Auto','Auto categorize'): cat=classify(desc)
        with engine.begin() as conn:
            conn.execute(text('INSERT INTO expenses(user_id,amount,description,category,expense_date,payment_method) VALUES(:u,:a,:d,:c,:dt,:p)'),{'u':user_id(),'a':amount,'d':desc,'c':cat,'dt':d,'p':method})
        flash('Expense saved.','success')
    except Exception: flash('Please enter a valid positive amount and description.','error')
    return redirect(url_for('dashboard'))

@app.route('/expense/delete/<int:eid>',methods=['POST'])
@login_required
def delete_expense(eid):
    with engine.begin() as conn: conn.execute(text('DELETE FROM expenses WHERE id=:id AND user_id=:u'),{'id':eid,'u':user_id()})
    flash('Expense deleted.','success'); return redirect(url_for('dashboard'))

@app.route('/income',methods=['POST'])
@login_required
def add_income():
    try:
        amount=float(request.form.get('amount','0')); desc=request.form.get('description','').strip(); dt=request.form.get('income_date') or date.today().isoformat()
        if amount<=0 or not desc: raise ValueError()
        with engine.begin() as conn: conn.execute(text('INSERT INTO income(user_id,amount,description,income_date) VALUES(:u,:a,:d,:dt)'),{'u':user_id(),'a':amount,'d':desc,'dt':dt})
        flash('Income recorded.','success')
    except Exception: flash('Enter a valid income amount and description.','error')
    return redirect(url_for('dashboard'))

@app.route('/budget',methods=['POST'])
@login_required
def save_budget():
    month=request.form.get('month',month_now()); cat=request.form.get('category','Other'); amt=float(request.form.get('amount','0'))
    if amt<=0: flash('Budget amount must be positive.','error')
    else:
        with engine.begin() as conn:
            # Portable update-or-insert approach
            existing=conn.execute(text('SELECT id FROM budgets WHERE user_id=:u AND month=:m AND category=:c'),{'u':user_id(),'m':month,'c':cat}).first()
            if existing: conn.execute(text('UPDATE budgets SET amount=:a WHERE id=:id'),{'a':amt,'id':existing[0]})
            else: conn.execute(text('INSERT INTO budgets(user_id,month,category,amount) VALUES(:u,:m,:c,:a)'),{'u':user_id(),'m':month,'c':cat,'a':amt})
        flash('Budget saved.','success')
    return redirect(url_for('dashboard',month=month))

@app.route('/export')
@login_required
def export_csv():
    rows=get_expenses(user_id()); output=io.StringIO(); w=csv.writer(output); w.writerow(['Date','Description','Category','Payment Method','Amount'])
    for r in rows: w.writerow([r['expense_date'],r['description'],r['category'],r['payment_method'],r['amount']])
    return Response(output.getvalue(),mimetype='text/csv',headers={'Content-Disposition':'attachment; filename=expenses.csv'})

@app.route('/import',methods=['POST'])
@login_required
def import_csv():
    f=request.files.get('file')
    if not f or not f.filename.lower().endswith('.csv'): flash('Please upload a CSV file.','error'); return redirect(url_for('dashboard'))
    try:
        reader=csv.DictReader(io.StringIO(f.stream.read().decode('utf-8-sig'))); count=0
        with engine.begin() as conn:
            for row in reader:
                amount=float(row.get('Amount') or row.get('amount') or 0); desc=(row.get('Description') or row.get('description') or '').strip()
                dt=row.get('Date') or row.get('date') or date.today().isoformat(); cat=row.get('Category') or row.get('category') or classify(desc); method=row.get('Method') or row.get('Payment Method') or 'Other'
                if amount>0 and desc: conn.execute(text('INSERT INTO expenses(user_id,amount,description,category,expense_date,payment_method) VALUES(:u,:a,:d,:c,:dt,:p)'),{'u':user_id(),'a':amount,'d':desc,'c':cat,'dt':dt,'p':method}); count+=1
        flash(f'Imported {count} expense(s).','success')
    except Exception: flash('CSV import failed. Check the CSV columns and date format.','error')
    return redirect(url_for('dashboard'))

@app.route('/api/summary')
@login_required
def api_summary():
    m=request.args.get('month',month_now()); s=summary_data(user_id(),m)
    return jsonify({'month_total':s['month_total'],'transactions':s['count'],'all_total':s['all_total'],'income':s['income_total'],'balance':s['balance'],'breakdown':s['breakdown'],'insights':insights(user_id(),m)})

@app.route('/ai-help')
@login_required
def ai_help(): return render_template('ai.html',username=session.get('username'))

@app.route('/api/ai',methods=['POST'])
@login_required
def ai_chat():
    message=request.json.get('message','').strip() if request.is_json else request.form.get('message','').strip()
    if not message: return jsonify({'reply':'Please enter a question.'})
    s=summary_data(user_id(),month_now()); expenses=s['current']; data={'month':month_now(),'monthly_total':s['month_total'],'income':s['income_total'],'balance':s['balance'],'categories':s['breakdown'],'transactions':[{'date':str(e['expense_date']),'description':e['description'],'category':e['category'],'amount':e['amount']} for e in expenses]}
    api_key=os.environ.get('OPENAI_API_KEY')
    if api_key:
        try:
            from openai import OpenAI
            client=OpenAI(api_key=api_key)
            resp=client.chat.completions.create(model=os.environ.get('AI_MODEL','gpt-4o-mini'),messages=[{'role':'system','content':'You are a helpful personal expense analysis assistant. Analyze only the provided authenticated user data. Be clear, practical and cautious. Do not claim to be a licensed financial adviser. Do not reveal, infer or ask for other users data. User financial data: '+json.dumps(data)},{'role':'user','content':message}],temperature=0.4)
            return jsonify({'reply':resp.choices[0].message.content})
        except Exception as ex: return jsonify({'reply':'AI service is currently unavailable. Please try again later. Basic insights: '+ ' '.join(insights(user_id(),month_now()))})
    # Useful fallback if API is not configured
    lower=message.lower(); b=s['breakdown']; total=s['month_total']
    if not expenses: reply='You have no expenses recorded this month yet. Add transactions first, and I can help analyze them.'
    elif any(k in lower for k in ['largest','most','category','where']):
        top=max(b,key=b.get) if b else 'None'; reply=f'Your largest spending category this month is {top}, at ₹{b.get(top,0):,.2f} ({(b.get(top,0)/total*100 if total else 0):.1f}% of spending). Total spending is ₹{total:,.2f}.'
    elif any(k in lower for k in ['save','saving','reduce','budget','cut']):
        reply=f'Your recorded spending is ₹{total:,.2f} this month. A starting point could be to set limits for your largest categories ({", ".join(sorted(b,key=b.get,reverse=True)[:2])}) and review non-essential purchases. This is a general suggestion based on your data.'
    elif any(k in lower for k in ['summary','analyse','analyze','month','spend']):
        reply=f'This month you recorded ₹{total:,.2f} across {s["count"]} transactions. Category totals: '+', '.join(f'{k}: ₹{v:,.2f}' for k,v in sorted(b.items(),key=lambda x:x[1],reverse=True))+f'. Income recorded: ₹{s["income_total"]:,.2f}; net: ₹{s["balance"]:,.2f}.'
    else: reply='I can help analyze your recorded spending. Ask me about your monthly summary, largest category, budgeting ideas, or saving strategies. For full conversational AI, add an OPENAI_API_KEY in Render Environment Variables.'
    return jsonify({'reply':reply})

@app.route('/health')
def health(): return jsonify({'status':'ok'})

if __name__=='__main__': app.run(debug=False)
