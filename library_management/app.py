from flask import Flask, render_template, request, redirect, url_for, session, flash
from models import db, User, Book, BorrowRecord
from datetime import datetime, timedelta
import sqlite3

app = Flask(__name__)
app.config['SECRET_KEY'] = 'your-secret-key-here'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///library.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db.init_app(app)

# 初始化数据库 - 使用应用上下文
with app.app_context():
    db.create_all()
    # 添加一些示例图书
    if Book.query.count() == 0:
        sample_books = [
            Book(title='Python编程从入门到实践', author='Eric Matthes', isbn='9787115428028',
                 publisher='人民邮电出版社', total_copies=5, available_copies=5),
            Book(title='数据库系统概念', author='Abraham Silberschatz', isbn='9787111407015',
                 publisher='机械工业出版社', total_copies=3, available_copies=3),
            Book(title='Flask Web开发实战', author='李辉', isbn='9787115480848',
                 publisher='人民邮电出版社', total_copies=2, available_copies=2),
            Book(title='数据结构与算法', author='严蔚敏', isbn='9787302147512',
                 publisher='清华大学出版社', total_copies=4, available_copies=4),
            Book(title='深入理解计算机系统', author='Randal E. Bryant', isbn='9787111544937',
                 publisher='机械工业出版社', total_copies=3, available_copies=3),
            Book(title='算法导论', author='Thomas H. Cormen', isbn='9787111407010',
                 publisher='机械工业出版社', total_copies=2, available_copies=2),
        ]
        for book in sample_books:
            db.session.add(book)
        db.session.commit()


# 登录检查装饰器
def login_required(f):
    from functools import wraps
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)

    return decorated_function


# 首页
@app.route('/')
def index():
    return redirect(url_for('login'))


# 用户注册
@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        name = request.form['name']
        id_number = request.form['id_number']

        # 检查用户名是否已存在
        if User.query.filter_by(username=username).first():
            flash('用户名已存在，请选择其他用户名')
            return render_template('register.html')

        # 检查证件号是否已注册
        if User.query.filter_by(id_number=id_number).first():
            flash('该证件号已注册')
            return render_template('register.html')

        # 创建新用户
        new_user = User(
            username=username,
            password=password,  # 实际项目中应该加密
            name=name,
            id_number=id_number
        )

        db.session.add(new_user)
        db.session.commit()

        flash('注册成功，请登录')
        return redirect(url_for('login'))

    return render_template('register.html')


# 用户登录
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']

        user = User.query.filter_by(username=username, password=password).first()

        if user:
            session['user_id'] = user.id
            session['username'] = user.username
            session['name'] = user.name
            flash(f'欢迎回来，{user.name}！')
            return redirect(url_for('dashboard'))
        else:
            flash('用户名或密码错误')

    return render_template('login.html')


# 用户登出
@app.route('/logout')
def logout():
    session.clear()
    flash('已成功退出登录')
    return redirect(url_for('login'))


# 仪表板
@app.route('/dashboard')
@login_required
def dashboard():
    user_id = session['user_id']

    # 获取用户的借阅记录
    borrow_records = BorrowRecord.query.filter_by(user_id=user_id).order_by(
        BorrowRecord.borrow_date.desc()
    ).limit(10).all()  # 只显示最近10条记录

    # 统计信息
    total_borrowed = BorrowRecord.query.filter_by(user_id=user_id).count()
    current_borrowed = BorrowRecord.query.filter_by(user_id=user_id, status='借阅中').count()
    overdue_count = len([r for r in borrow_records if r.is_overdue()])

    return render_template('dashboard.html',
                           borrow_records=borrow_records,
                           total_borrowed=total_borrowed,
                           current_borrowed=current_borrowed,
                           overdue_count=overdue_count)


# 图书列表与搜索
@app.route('/books')
@login_required
def books():
    search_query = request.args.get('search', '')

    if search_query:
        # 搜索功能：按书名、作者、出版社搜索
        book_list = Book.query.filter(
            db.or_(
                Book.title.contains(search_query),
                Book.author.contains(search_query),
                Book.publisher.contains(search_query)
            )
        ).all()
    else:
        book_list = Book.query.all()

    return render_template('books.html', books=book_list, search_query=search_query)


# 借阅图书
@app.route('/borrow/<int:book_id>', methods=['POST'])
@login_required
def borrow_book(book_id):
    user_id = session['user_id']
    book = Book.query.get_or_404(book_id)

    # 检查库存
    if book.available_copies <= 0:
        flash('该图书暂无库存')
        return redirect(url_for('books'))

    # 检查是否已借阅同一本书且未归还
    existing_borrow = BorrowRecord.query.filter_by(
        user_id=user_id,
        book_id=book_id,
        status='借阅中'
    ).first()

    if existing_borrow:
        flash('您已借阅该书且尚未归还')
        return redirect(url_for('books'))

    # 检查用户是否有逾期未还的图书
    overdue_records = BorrowRecord.query.filter_by(
        user_id=user_id,
        status='借阅中'
    ).all()

    overdue_count = len([r for r in overdue_records if r.is_overdue()])
    if overdue_count > 0:
        flash('您有逾期未还的图书，请先归还逾期图书')
        return redirect(url_for('overdue_management'))

    # 创建借阅记录
    due_date = datetime.now() + timedelta(days=30)  # 借阅期限30天

    borrow_record = BorrowRecord(
        user_id=user_id,
        book_id=book_id,
        due_date=due_date
    )

    # 更新图书库存
    book.available_copies -= 1

    db.session.add(borrow_record)
    db.session.commit()

    flash(f'成功借阅《{book.title}》，请在{due_date.strftime("%Y-%m-%d")}前归还')
    return redirect(url_for('dashboard'))


# 归还图书
@app.route('/return_book/<int:record_id>')
@login_required
def return_book(record_id):
    record = BorrowRecord.query.get_or_404(record_id)

    # 检查是否是当前用户的借阅记录
    if record.user_id != session['user_id']:
        flash('无权操作此记录')
        return redirect(url_for('dashboard'))

    # 检查是否已经归还
    if record.status == '已归还':
        flash('该图书已归还')
        return redirect(url_for('dashboard'))

    # 更新借阅记录
    record.return_date = datetime.now()
    record.status = '已归还'

    # 更新图书库存
    book = Book.query.get(record.book_id)
    book.available_copies += 1

    db.session.commit()

    # 检查是否有逾期
    if record.is_overdue():
        overdue_days = (datetime.now() - record.due_date).days
        flash(f'成功归还《{book.title}》，逾期{overdue_days}天')
    else:
        flash(f'成功归还《{book.title}》')

    return redirect(url_for('dashboard'))


# 逾期管理
@app.route('/overdue')
@login_required
def overdue_management():
    user_id = session['user_id']

    # 获取逾期记录
    overdue_records = BorrowRecord.query.filter_by(
        user_id=user_id,
        status='借阅中'
    ).all()

    overdue_records = [r for r in overdue_records if r.is_overdue()]

    # 计算逾期天数
    for record in overdue_records:
        record.overdue_days = record.overdue_days()

    return render_template('overdue.html', overdue_records=overdue_records)


# 个人资料页面
@app.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    user = User.query.get(session['user_id'])

    if request.method == 'POST':
        current_password = request.form['current_password']
        new_password = request.form['new_password']
        confirm_password = request.form['confirm_password']

        # 验证当前密码
        if current_password != user.password:
            flash('当前密码错误')
            return render_template('profile.html', user=user)

        # 验证新密码和确认密码是否一致
        if new_password != confirm_password:
            flash('新密码和确认密码不一致')
            return render_template('profile.html', user=user)

        # 更新密码
        user.password = new_password
        db.session.commit()

        flash('密码修改成功')
        return redirect(url_for('profile'))

    return render_template('profile.html', user=user)


# 错误处理页面
@app.errorhandler(404)
def page_not_found(e):
    return render_template('404.html'), 404


@app.errorhandler(500)
def internal_server_error(e):
    return render_template('500.html'), 500


if __name__ == '__main__':
    app.run(debug=True)