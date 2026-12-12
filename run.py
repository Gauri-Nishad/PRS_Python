from backend.app import app


if __name__ == "__main__":
    with app.app_context():
        from backend.app import db

        db.create_all()
    app.run(host="127.0.0.1", port=5000, debug=True)
