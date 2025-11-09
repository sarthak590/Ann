from flask import Flask, render_template, request, redirect, session, jsonify, flash
import json
from cs50 import SQL
from functools import wraps
from flask_login import login_required
from flask_session import Session
import requests
import re
from flask_mail import Mail, Message # For sending mails to the users
from flask_cors import CORS # To access api hosted on another domain
#from tenacity import retry, wait_random_exponential, stop_after_attempt
import google.generativeai as genai
import pandas as pd
import os
from datetime import datetime
from werkzeug.utils import secure_filename




gemeni_key = ""
genai.configure(api_key=gemeni_key)


app = Flask(__name__)

CORS(app, resources = {r"/*": {"origins": "*"}}) # Enable CORS for all resources


# Configure session to use filesystem (instead of signed cookies)
app.config["SESSION_PERMANENT"] = False
app.config["SESSION_TYPE"] = "filesystem"
Session(app)

# Configure CS50 Library to use SQLite database
db = SQL("sqlite:///ann.db")

# Flask-Mail Configuration
app.config['MAIL_SERVER'] = 'smtp.gmail.com'
app.config['MAIL_PORT'] = 587
app.config['MAIL_USE_TLS'] = True
app.config['MAIL_USE_SSL'] = False
app.config['MAIL_USERNAME'] = 'your_email_id'
app.config['MAIL_PASSWORD'] = 'app_password'
app.config['MAIL_DEFAULT_SENDER'] = ('Ann a teaser', 'your_mailId')
mail = Mail(app)

def login_required(f):
    """
    Decorate routes to require login.

    https://flask.palletsprojects.com/en/latest/patterns/viewdecorators/
    """

    @wraps(f)
    def decorated_function(*args, **kwargs):
        if session.get("user_id") is None:
            return redirect("/login")
        return f(*args, **kwargs)

    return decorated_function

# Rendring the default page
@app.route("/")
def index():
    """Shows the ahout page"""
    return render_template("index.html")

@app.route("/sign_up", methods=["GET", "POST"])
def sign_up():
    if request.method == "POST":
        print("📩 Incoming signup request...")

        # Detect JSON or form data
        if request.is_json:
            data = request.get_json(force=True)
            print("✅ JSON received:", data)
            email = data.get("email")
            password = data.get("password")
            confirmation = data.get("confirm_password")
        else:
            print("⚠️  Not JSON, using form data.")
            email = request.form.get("email")
            password = request.form.get("password")
            confirmation = request.form.get("confirm_password")

        print(f"📧 Email: {email}, Password: {password}, Confirm: {confirmation}")

        # --- Validation ---
        if not email or not password or not confirmation:
            print("❌ Missing field(s)")
            return jsonify({"error": "Please fill all fields"}), 400

        if password != confirmation:
            print("❌ Passwords do not match")
            return jsonify({"error": "Passwords do not match"}), 400

        existing_user = db.execute("SELECT email FROM cuserlogin WHERE email = ?", email)
        if existing_user:
            print("❌ Email already registered")
            return jsonify({"error": "Email already registered"}), 400

        # Save new user
        db.execute("INSERT INTO cuserlogin (email, password) VALUES (?, ?)", email, password)
        new_user_id = db.execute("SELECT id FROM cuserlogin WHERE email = ?", email)[0]["id"]
        session["user_id"] = new_user_id

        print(f"✅ User created successfully: {email} (ID: {new_user_id})")
        return jsonify({"message": "User registered successfully"}), 200

    return render_template("sign_up.html")



    
@app.route("/complete_profile", methods=["GET", "POST"])
def complete_profile():
    # Ensure user is logged in
    if "user_id" not in session:
        flash("Please log in first.")
        return redirect("/login")

    if request.method == "POST":
        # Collect form data
        name = request.form.get("name")
        age = request.form.get("age")
        height = request.form.get("height")
        weight = request.form.get("weight")
        gender = request.form.get("gender")
        goal = request.form.get("goal")
        allergies = request.form.get("allergies")

        # Validate required fields
        if not all([name, age, height, weight, gender, goal]):
            flash("Please fill out all required fields.")
            return redirect("/complete_profile")

        # Check if the user already has a profile
        existing_profile = db.execute("SELECT * FROM userprofile WHERE user_id = ?", session["user_id"])

        if existing_profile:
            flash("You already have a profile.")
            return redirect("/dashboard")

        # Insert new profile
        db.execute("""
            INSERT INTO userprofile (user_id, name, age, height, weight, gender, goal, allergies)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, session["user_id"], name, age, height, weight, gender, goal, allergies)

        # Store the user's name in session for global access
        session["user_name"] = name

        flash("Profile saved successfully!")
        return redirect("/home")


    # Render the profile form on GET request
    return render_template("complete_profile.html")


# Users log in
@app.route('/login', methods=["GET", "POST"])
def login():
    """Log user in"""

    # Forget any user_id
    session.clear()
    # User reached route via POST (as by submitting a form via POST)
    if request.method == "POST":
        # Ensure username was submitted
        if not request.form.get("email"):
            return "must provide email", 403

        # Ensure password was submitted
        elif not request.form.get("password"):
            return "must provide password", 403

        # Query database for username
        rows = db.execute(
            "SELECT * FROM cuserlogin WHERE email = ?", request.form.get("email")
        )

        # Check if the user exists and the password matches
        if len(rows) != 1 or rows[0]["password"] != request.form.get("password"):
            return "Invalid username or password"

        # Remember which user has logged in
        session["user_id"] = rows[0]["id"]
        # Fetch user name for session
        user_info = db.execute("SELECT name FROM userprofile WHERE user_id = ?", session["user_id"])
        if user_info:
            session["user_name"] = user_info[0]["name"]
        else:
            session["user_name"] = None

        # Redirect user to home page
        return redirect("/home")

    else:
            return render_template('login.html')
        
# users can logout
@app.route("/logout")
def logout():
    """Log user out"""
    # Forget any user_id
    session.clear()
    # Redirect user to login form
    return redirect("/")

# Rendring the default page
@app.route("/home")
@login_required
def home():
    """Dashboard page after login — shows calorie progress dynamically."""
    user_id = session["user_id"]

    # Get user details
    user = db.execute("SELECT * FROM userprofile WHERE user_id = ?", user_id)
    if not user:
        flash("Please complete your profile first.", "warning")
        return redirect("/complete_profile")

    user = user[0]

    # --- Calculate calorie goal ---
    height = float(user["height"])
    weight = float(user["weight"])
    age = int(user["age"])
    gender = user["gender"]
    goal = user["goal"]

    # Calculate BMR
    if gender.lower() == "male":
        bmr = 10 * weight + 6.25 * height - 5 * age + 5
    else:
        bmr = 10 * weight + 6.25 * height - 5 * age - 161

    # Adjust calories based on goal
    maintenance = bmr * 1.55
    goal_calories = maintenance - 500 if "loss" in goal.lower() else (
        maintenance + 300 if "gain" in goal.lower() else maintenance
    )

    # Get consumed calories (from today's food logs)
    total = db.execute(
        "SELECT SUM(calories) AS total FROM food_logs WHERE user_id = ? AND date_logged = date('now')",
        user_id
    )[0]["total"] or 0

    remaining = max(goal_calories - total, 0)
    percent = min((total / goal_calories) * 100, 100)

    return render_template(
        "home.html",
        name=session.get("user_name", "User"),
        goal_calories=round(goal_calories),
        consumed=round(total),
        remaining=round(remaining),
        percent=round(percent, 1),
        show_image=False
    )

    

@app.context_processor
def inject_user_name():
    """Make user's name available globally in all templates"""
    return {"name": session.get("user_name")}
@app.route("/analyze_image", methods=["POST"])
@login_required
def analyze_image():
    if "image" not in request.files:
        return jsonify({"success": False, "error": "No file uploaded"})

    image = request.files["image"]
    filename = secure_filename(image.filename)
    os.makedirs("static/uploads", exist_ok=True)
    image_path = os.path.join("static/uploads", filename)
    image.save(image_path)

    try:
        # ✅ Use the correct Gemini Vision model
        model = genai.GenerativeModel("gemini-2.5-flash")

        prompt = """
        You are a professional nutrition expert.
        Look at the provided food image and identify the food.
        Then estimate its calorie content.
        Return ONLY a valid JSON in this format:
        {
          "food_name": "string",
          "calories": "number"
        }
        Example:
        {
          "food_name": "Paneer Butter Masala",
          "calories": "380"
        }
        """

        # ✅ Prepare image data correctly
        with open(image_path, "rb") as img_file:
            image_data = {
                "mime_type": f"image/{filename.split('.')[-1].lower()}",
                "data": img_file.read()
            }

        # ✅ Send prompt and image as a combined input
        response = model.generate_content([prompt, image_data])
        text = response.text.strip()

        # ✅ Try to extract JSON safely
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if match:
            data = json.loads(match.group(0))
            return jsonify({"success": True, **data})
        else:
            print("Raw AI Response:", text)
            return jsonify({"success": False, "error": "AI returned invalid response"})

    except Exception as e:
        print("Error:", e)
        return jsonify({"success": False, "error": str(e)})

    
@app.route("/user_info", methods=["GET", "POST"])
@login_required
def user_info():
    """Display and update user profile info"""

    user_id = session["user_id"]

    # Fetch current user info
    user = db.execute("SELECT * FROM userprofile WHERE user_id = ?", user_id)

    if not user:
        return redirect("/complete_profile")

    user = user[0]

    # ✅ Fetch all blogs written by this user
    blogs = db.execute("SELECT id, title, content, created_at FROM blogs WHERE user_id = ? ORDER BY created_at DESC", user_id)

    if request.method == "POST":
        # Collect updated data
        name = request.form.get("name")
        age = request.form.get("age")
        height = request.form.get("height")
        weight = request.form.get("weight")
        gender = request.form.get("gender")
        goal = request.form.get("goal")
        allergies = request.form.get("allergies")

        if not all([name, age, height, weight, gender, goal]):
            flash("⚠️ Please fill in all required fields.", "warning")
            return redirect("/user_info")

        # Update user info
        db.execute("""
            UPDATE userprofile
            SET name = ?, age = ?, height = ?, weight = ?, gender = ?, goal = ?, allergies = ?
            WHERE user_id = ?
        """, name, age, height, weight, gender, goal, allergies, user_id)

        flash("✅ Your profile has been updated successfully!", "success")
        return redirect("/user_info")

    # ✅ Pass blogs to the template
    return render_template("user_info.html", user=user, blogs=blogs)


    

def is_food_related(title, content):
    """Use Gemini API to check if the blog is about food, diet, or health."""
    model = genai.GenerativeModel("gemini-2.0-flash")

    prompt = f"""
    You are a content classifier. Determine whether the following blog is about food, nutrition, recipes, 
    health, or diet. Respond only with 'YES' or 'NO'.

    Blog Title: {title}
    Blog Content: {content}
    """

    response = model.generate_content(prompt)
    result = response.text.strip().upper()

    return "YES" in result

@app.route("/blogs", methods=["GET", "POST"])
@login_required
def blogs():
    user_id = session["user_id"]

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        content = request.form.get("content", "").strip()

        if not title or not content:
            flash("Please fill in both title and content.", "warning")
            return redirect("/blogs")

        # 1) Moderation step: ask Gemini whether to allow or reject the content.
        try:
            mod_model = genai.GenerativeModel("gemini-2.0-flash")
            mod_prompt = f"""
You are a content moderator for a fitness & lifestyle blog platform. Decide whether the following submission should be ALLOWED or REJECTED from being posted publicly.
Reject examples: pornographic/explicit sexual content, hate speech, threats/illegal activity, self-harm promotion, disallowed sexual content involving minors, or obvious spam/scam content. Also reject if it's clearly not about human-appropriate content (garbage or nonsensical spam).

Respond with exactly one short word ONLY: ALLOW or REJECT.
If REJECT, also on the next line include a one-line reason (no more than 12 words).

Submission:
Title: {title}
Content: {content}
"""
            mod_resp = mod_model.generate_content(mod_prompt)
            mod_text = mod_resp.text.strip()
            # simple parsing:
            first_line = mod_text.splitlines()[0].strip().upper() if mod_text else "REJECT"
            reason = ""
            if first_line == "REJECT":
                # get optional reason if provided in second line
                if len(mod_text.splitlines()) > 1:
                    reason = mod_text.splitlines()[1].strip()
            allow_post = (first_line == "ALLOW")
        except Exception as e:
            print("Moderation error:", e)
            # Fail-safe: reject and show user polite message (safer than allowing harmful content)
            allow_post = False
            reason = "Moderation service unavailable"

        if not allow_post:
            flash(f"Your post was blocked: {reason or 'violates content policy'}", "danger")
            return redirect("/blogs")

        # 2) Classification: fitness vs general (Gemini)
        try:
            cls_model = genai.GenerativeModel("gemini-2.0-flash")
            cls_prompt = f"""
Classify the following blog content as exactly one word: fitness or general.
Only respond with that one word (fitness or general).

Title: {title}
Content: {content}
"""
            cls_resp = cls_model.generate_content(cls_prompt)
            category = cls_resp.text.strip().lower()
            if category not in ["fitness", "general"]:
                category = "general"
        except Exception as e:
            print("Classification error:", e)
            category = "general"

        # 3) Insert into DB (only after moderation passes)
        db.execute(
            "INSERT INTO blogs (user_id, title, content, category) VALUES (?, ?, ?, ?)",
            user_id, title, content, category
        )

        flash(f"Blog added successfully under {category.title()} section!", "success")
        return redirect("/blogs")

    # GET: fetch posts (existing code)
    fitness_blogs = db.execute("""
        SELECT blogs.*, userprofile.name
        FROM blogs
        JOIN cuserlogin ON blogs.user_id = cuserlogin.id
        JOIN userprofile ON userprofile.user_id = cuserlogin.id
        WHERE category = 'fitness'
        ORDER BY blogs.created_at DESC
    """)

    general_blogs = db.execute("""
        SELECT blogs.*, userprofile.name
        FROM blogs
        JOIN cuserlogin ON blogs.user_id = cuserlogin.id
        JOIN userprofile ON userprofile.user_id = cuserlogin.id
        WHERE category = 'general'
        ORDER BY blogs.created_at DESC
    """)

    return render_template(
        "blogs.html",
        fitness_blogs=fitness_blogs,
        general_blogs=general_blogs,
        user_id=user_id
    )



@app.route("/delete_blog/<int:blog_id>", methods=["POST"])
@login_required
def delete_blog(blog_id):
    user_id = session["user_id"]

    blog = db.execute("SELECT * FROM blogs WHERE id = ?", blog_id)
    if not blog:
        flash("Blog not found.", "danger")
        return redirect("/blogs")

    if blog[0]["user_id"] != user_id:
        flash("You can only delete your own blogs.", "warning")
        return redirect("/blogs")

    db.execute("DELETE FROM blogs WHERE id = ?", blog_id)
    flash("🗑️ Blog deleted successfully!", "success")
    return redirect("/blogs")


@app.route("/create_your_own", methods=["GET", "POST"])
@login_required
def create_your_own():
    """Generate AI-based recipe using Gemini (based on ingredients or dish name)."""

    user_id = session["user_id"]

    # Fetch user's allergies
    prof = db.execute("SELECT allergies FROM userprofile WHERE user_id = ?", user_id)
    allergies = prof[0]["allergies"] if prof and prof[0].get("allergies") else ""

    if request.method == "POST":
        # Collect user inputs
        ingredients = request.form.get("ingredients", "").strip()
        food_name = request.form.get("food_name", "").strip()
        quantity = request.form.get("quantity", "").strip()
        preference = request.form.get("preference", "").strip()

        # Validate: at least one of ingredients or dish name
        if not ingredients and not food_name:
            flash("Please provide at least ingredients or a dish name.", "warning")
            return redirect("/create_your_own")

        # Validate quantity if entered
        if quantity:
            try:
                qty_val = float(quantity)
                if qty_val <= 0:
                    flash("Quantity must be a positive number.", "warning")
                    return redirect("/create_your_own")
            except ValueError:
                flash("Quantity must be numeric.", "warning")
                return redirect("/create_your_own")

        # Build Gemini prompt dynamically
        prompt = f"""
        You are a professional chef in a michelin star restaurant. 
        Return ONLY valid JSON (no explanations or markdown) in this structure:
        {{
            "title": "",
            "description": "",
            "servings": "",
            "prep_time": "",
            "cook_time": "",
            "total_time": "",
            "ingredients": ["ingredient with quantity"],
            "steps": ["step 1", "step 2", "step 3"],
            "calories": "",
            "nutrition_summary": "",
            "tags": ["tag1", "tag2"]
        }}

        Use the following user information:
        - Dish: {food_name or "Not specified"}
        - Ingredients: {ingredients or "Not specified"}
        - Quantity: {quantity or "1"}
        - Preference: {preference or "Not specified"}
        - Allergies to avoid: {allergies or "None"}

        Make sure the recipe avoids allergens, provides calorie info, and is easy to follow.
        Return ONLY JSON — no text before or after it.
        """

        # --- Call Gemini ---
        try:
            model = genai.GenerativeModel("gemini-2.0-flash")  # or gemini-2.0-flash if available
            response = model.generate_content(prompt)
            result = response.text.strip()
        except Exception as e:
            print("Gemini API Error:", e)
            flash("Error generating recipe. Please try again later.", "danger")
            return render_template("create_your_own.html", allergies=allergies, show_image=False)


        # --- Try to extract valid JSON from the response ---
        recipe_data = None
        try:
            # Use regex to find JSON block even if Gemini adds text
            json_match = re.search(r"\{.*\}", result, re.DOTALL)
            if json_match:
                clean_json = json_match.group(0)
                recipe_data = json.loads(clean_json)
            else:
                flash("Could not extract valid recipe data. Please try again.", "warning")
        except Exception as e:
            print("JSON Parse Error:", e)
            flash("Error parsing recipe data. Please try again.", "danger")

        # Render the page with recipe
        return render_template(
            "create_your_own.html",
            recipe_data=recipe_data,
            allergies=allergies,
            ingredients=ingredients,
            food_name=food_name,
            quantity=quantity,
            preference=preference,
            show_image=False
        )

    # GET request
    return render_template("create_your_own.html", allergies=allergies, show_image=False)

@app.route("/save_recipe", methods=["POST"])
@login_required
def save_recipe():
    """Save AI-generated recipe to the 'recipes' table."""
    user_id = session["user_id"]

    title = request.form.get("title")
    content = request.form.get("content")
    calories = request.form.get("calories")

    if not title or not content:
        flash("Recipe data missing. Please generate again.", "warning")
        return redirect("/create_your_own")

    # Save recipe to DB
    db.execute(
        "INSERT INTO recipes (user_id, title, content, calories) VALUES (?, ?, ?, ?)",
        user_id, title, content, calories
    )

    flash("Recipe saved successfully! 📘", "success")
    return redirect("/email_recipe")

@app.route("/email_recipe", methods=["GET", "POST"])
@login_required
def email_recipe():
    """Show saved recipes (GET) or send one via email (POST)."""
    user_id = session["user_id"]

    # Get user's email
    user = db.execute("SELECT email FROM cuserlogin WHERE id = ?", user_id)
    user_email = user[0]["email"] if user else None

    if request.method == "POST":
        recipe_text = request.form.get("recipe_text")

        if not recipe_text:
            flash("No recipe content to send.", "warning")
            return redirect("/email_recipe")

        # 🧾 Create a styled HTML version of the recipe
        html_body = f"""
        <html>
        <body style="font-family: Arial, sans-serif; background-color: #fffaf7; padding: 20px;">
            <div style="max-width: 600px; margin: auto; background: #ffffff; border-radius: 10px; box-shadow: 0 4px 10px rgba(0,0,0,0.08); padding: 25px;">
                <h2 style="color: #ff4d4d; text-align: center;">🍳 Your Saved Recipe from ANN</h2>
                <hr style="border-top: 2px solid #ff4d4d; width: 80%;">
                <p style="white-space: pre-wrap; color: #444; line-height: 1.6;">{recipe_text}</p>
                <hr>
                <p style="font-size: 14px; color: #888; text-align: center;">
                    Sent with ❤️ by <strong>Ann</strong> — Your AI Nutrition & Recipe Assistant
                </p>
            </div>
        </body>
        </html>
        """

        try:
            msg = Message(
                subject="Your Saved Recipe 🍳",
                recipients=[user_email],
                body=recipe_text,       # fallback plain text
                html=html_body          # the beautiful HTML version
            )
            mail.send(msg)
            flash(f"Recipe sent successfully to {user_email} 💌", "success")

        except Exception as e:
            print("Email Error:", e)
            flash("Error sending email. Please try again later.", "danger")

        return redirect("/email_recipe")

    # GET request — show saved recipes
    recipes = db.execute(
        "SELECT * FROM recipes WHERE user_id = ? ORDER BY created_at DESC",
        user_id
    )

    return render_template("email_recipe.html", recipes=recipes, show_image=False)

@app.route("/unsave_recipe/<int:recipe_id>", methods=["POST"])
@login_required
def unsave_recipe(recipe_id):
    """Remove a saved recipe for the logged-in user"""
    user_id = session["user_id"]

    # Ensure the recipe belongs to the logged-in user before deleting
    db.execute("DELETE FROM recipes WHERE id = ? AND user_id = ?", recipe_id, user_id)

    flash("❌ Recipe removed from saved list.", "info")
    return redirect("/email_recipe")


@app.route("/recommended")
@login_required
def recommended():
    """Display recommended foods based on user goal, allergies, and detected region."""
    user_id = session["user_id"]

    # Fetch user info
    profile = db.execute("SELECT goal, allergies FROM userprofile WHERE user_id = ?", user_id)
    goal = profile[0]["goal"] if profile else "Maintain"
    allergies = profile[0]["allergies"] if profile else ""

    # Load the dataset
    df = pd.read_csv("static/data/FoodNutritionFNL.csv")
    df.columns = [c.strip() for c in df.columns]
    df.fillna("", inplace=True)

    # 1️⃣ Filter by allergies
    if allergies:
        df = df[~df["Food Items"].str.contains(allergies, case=False, na=False)]

    # 2️⃣ Filter by goal
    goal_lower = str(goal).lower()
    df_goal = df[df["Goal"].str.lower().str.contains(goal_lower, na=False)]

    if df_goal.empty:
        df_goal = df  # fallback to all foods

    # 3️⃣ Group by Category for display
    grouped = df_goal.groupby(df_goal["Category"].replace("", "Other"))
    categories = {}
    for cat, items in grouped:
        categories[cat] = items.head(10).to_dict(orient="records")

    return render_template("recommended.html", categories=categories, goal=goal)

def get_region_from_coords(lat, lon):
    """Map location to Region in CSV (Indian / Western / International)."""
    try:
        url = f"https://nominatim.openstreetmap.org/reverse?format=json&lat={lat}&lon={lon}"
        headers = {"User-Agent": "ANN-DietApp/1.0"}
        res = requests.get(url, headers=headers, timeout=5)
        if res.status_code == 200:
            data = res.json()
            country = data.get("address", {}).get("country", "").lower()

            if "india" in country:
                return "Indian"
            elif any(x in country for x in [
                "united states", "uk", "canada", "australia", "france", "germany", "italy", "spain"
            ]):
                return "Western"
            else:
                return "International"
        return "Indian"
    except Exception as e:
        print("Geo error:", e)
        return "Indian"


@app.route("/get_region_recommendations", methods=["POST"])
@login_required
def get_region_recommendations():
    """Return foods filtered by goal, allergies, cravings, and detected region."""
    data = request.get_json()
    lat, lon = data.get("lat"), data.get("lon")

    region = get_region_from_coords(lat, lon)

    user_id = session["user_id"]
    profile = db.execute("SELECT goal, allergies FROM userprofile WHERE user_id = ?", user_id)
    goal = profile[0]["goal"] if profile else "Maintain"
    allergies = profile[0]["allergies"] if profile else ""

    df = pd.read_csv("static/data/FoodNutritionFNL.csv")
    df.columns = [c.strip() for c in df.columns]
    df.fillna("", inplace=True)

    # Allergy filter
    if allergies:
        df = df[~df["Food Items"].str.contains(allergies, case=False, na=False)]

    # Goal + Region filter
    df_filtered = df[
        (df["Goal"].str.lower().str.contains(goal.lower(), na=False)) &
        (df["Region"].str.lower().str.contains(region.lower(), na=False))
    ]

    # 🟢 Recommended (Goal + Region)
    recommended = df_filtered.head(6).to_dict(orient="records")

    # 🍴 Cravings (Cravings = Yes)
    cravings = df_filtered[df_filtered["Cravings"].str.lower() == "yes"].head(6).to_dict(orient="records")

    # ⚪ All Foods (goal-based)
    all_foods = df[df["Goal"].str.lower().str.contains(goal.lower(), na=False)].head(6).to_dict(orient="records")

    return jsonify({
        "region": region,
        "recommended": recommended,
        "cravings": cravings,
        "all_foods": all_foods
    })
    
    
@app.route("/generate_recipe", methods=["POST"])
@login_required
def generate_recipe():
    """Generate an AI recipe for a clicked food item via Gemini."""
    data = request.get_json()
    food_item = data.get("food_item", "").strip()

    if not food_item:
        return jsonify({"error": "No food item provided"}), 400

    # Fetch user allergies (for safety)
    user_id = session["user_id"]
    profile = db.execute("SELECT allergies FROM userprofile WHERE user_id = ?", user_id)
    allergies = profile[0]["allergies"] if profile and profile[0].get("allergies") else "None"

    try:
        # Build a consistent Gemini prompt (same style as create_your_own)
        prompt = f"""
        You are a professional Indian nutritionist and chef.
        Generate a healthy, easy-to-follow recipe for the dish "{food_item}".
        Avoid any ingredients that include: {allergies}.
        
        Return the recipe in readable text format with:
        - Short intro
        - Ingredients (with quantities)
        - Step-by-step instructions
        - Approximate calories and protein info
        - Cooking time and serving size
        - A final line: 'Suitable for: Weight loss / Muscle gain / Maintenance'

        Keep it concise and relevant to Indian dietary preferences if possible.
        """

        model = genai.GenerativeModel("gemini-2.0-flash")
        response = model.generate_content(prompt)
        recipe = response.text.strip()

        return jsonify({"recipe": recipe})

    except Exception as e:
        print("Gemini Recipe Error:", e)
        return jsonify({"error": "Failed to generate recipe. Please try again later."}), 500

@app.route("/search_food", methods=["POST"])
@login_required
def search_food():
    """Search across entire dataset and return matching foods."""
    data = request.get_json()
    query = (data.get("query") or "").strip().lower()

    if not query:
        return jsonify({"results": []})

    df = pd.read_csv("static/data/FoodNutritionFNL.csv")
    df.columns = [c.strip() for c in df.columns]
    df.fillna("", inplace=True)

    # Search across name, category, and region
    mask = (
        df["Food Items"].str.lower().str.contains(query, na=False) |
        df["Category"].str.lower().str.contains(query, na=False) |
        df["Region"].str.lower().str.contains(query, na=False)
    )
    results = df[mask].head(10).to_dict(orient="records")

    return jsonify({"results": results})


@app.route("/food_details/<dish_name>")
@login_required
def food_details(dish_name):
    """Fetch detailed recipe info for selected dish from CSV + Gemini"""
    

    # Load dataset
    df = pd.read_csv("static/data/IndianFoodDatasetCSV.csv")

    # Clean & match dish name (case-insensitive)
    df["TranslatedRecipeName"] = df["TranslatedRecipeName"].astype(str)
    food = df[df["TranslatedRecipeName"].str.lower() == dish_name.lower()]

    if food.empty:
        flash("Recipe not found in dataset.", "warning")
        return redirect("/recommended")

    food = food.iloc[0]  # get the first matching row

    # Prepare base info
    ingredients = food["TranslatedIngredients"]
    cuisine = food["Cuisine"]
    diet = food["Diet"]
    course = food["Course"]
    calories = food.get("Calories", "N/A")

    # Use Gemini to generate full recipe
    model = genai.GenerativeModel("gemini-2.0-flash")

    prompt = f"""
    Generate a detailed recipe for the Indian dish "{dish_name}".
    Include:
    - A short description
    - Ingredients list with proper formatting
    - Step-by-step instructions
    - Prep time, Cook time, Total time
    - Calories (approx. {calories})
    - Tags based on cuisine ({cuisine}), diet ({diet}), and course ({course})
    Ingredients to use: {ingredients}
    Return only readable text (no JSON).
    """

    response = model.generate_content(prompt)
    recipe_text = response.text.strip()

    return render_template(
        "food_details.html",
        dish_name=dish_name,
        cuisine=cuisine,
        diet=diet,
        calories=calories,
        recipe_text=recipe_text,
        show_image=False
    )
@app.route("/track_calories")
@login_required
def track_calories():
    user_id = session["user_id"]
    user = db.execute("SELECT * FROM userprofile WHERE user_id = ?", user_id)[0]

    height = float(user["height"])
    weight = float(user["weight"])
    age = int(user["age"])
    gender = user["gender"]
    goal = user["goal"]

    # Calculate calories
    if gender.lower() == "male":
        bmr = 10 * weight + 6.25 * height - 5 * age + 5
    else:
        bmr = 10 * weight + 6.25 * height - 5 * age - 161
    maintenance = bmr * 1.55
    goal_calories = maintenance - 500 if "loss" in goal.lower() else (
        maintenance + 300 if "gain" in goal.lower() else maintenance)

    logs = db.execute(
        "SELECT * FROM food_logs WHERE user_id = ? AND date_logged = date('now') ORDER BY id DESC",
        user_id
    )
    total = db.execute(
        "SELECT SUM(calories) AS total FROM food_logs WHERE user_id = ? AND date_logged = date('now')",
        user_id
    )[0]["total"] or 0

    remaining = max(goal_calories - total, 0)
    percent = min((total / goal_calories) * 100, 100)

    return render_template(
        "track_calories.html",
        consumed=round(total),
        goal_calories=round(goal_calories),
        remaining=round(remaining),
        percent=round(percent, 1),
        logs=logs,
        show_image=False
    )
@app.route("/add_food", methods=["POST"])
@login_required
def add_food():
    """Save the food item with its calories (calculated earlier or manually entered)."""
    user_id = session["user_id"]
    food_name = request.form.get("food_name")
    calories = request.form.get("calories")

    if not food_name:
        flash("Please enter a food name.", "warning")
        return redirect("/track_calories")

    if not calories:
        flash("Please estimate or enter calories before adding.", "warning")
        return redirect("/track_calories")

    try:
        calories = float(calories)
    except ValueError:
        flash("Calories must be a valid number.", "danger")
        return redirect("/track_calories")

    db.execute(
        "INSERT INTO food_logs (user_id, food_name, calories) VALUES (?, ?, ?)",
        user_id, food_name, calories
    )

    flash(f"{food_name} added ({calories} kcal)", "success")
    return redirect("/track_calories")

@app.route("/get_calories", methods=["POST"])
@login_required
def get_calories():
    """Estimate calories for a food using Gemini (no DB insert here)"""
    print("heioqwhrwonfowenfoewpf")
    data = request.get_json()
    food_name = data.get("food_name", "").strip()

    if not food_name:
        return jsonify({"success": False, "error": "No food name provided"})

    model = genai.GenerativeModel("gemini-2.0-flash")
    prompt = f"""
    Estimate total calories (in kcal) for this food: "{food_name}".
    Respond only with a number, no text.
    """

    try:
        response = model.generate_content(prompt)
        result_text = response.text.strip()
        calories = float("".join(ch for ch in result_text if ch.isdigit() or ch == '.'))
        return jsonify({"success": True, "calories": calories})
    except Exception as e:
        print("Error fetching calories:", e)
        return jsonify({"success": False, "error": "Gemini request failed"})
    
@app.route("/chatbot", methods=["GET"])
@login_required
def chatbot():
    return render_template("chatbot.html")


@app.route("/get_response", methods=["POST"])
@login_required
def get_response():
    """Chat endpoint for ANN’s AI Assistant."""
    user_message = request.json.get("message", "").strip()

    if not user_message:
        return jsonify({"response": "Please type something!"})

    # 💬 Gemini API logic
    try:
        model = genai.GenerativeModel("gemini-2.0-flash")
        prompt = f"""
        You are ANN, a friendly and knowledgeable fitness & diet chatbot.
        You are helpful, motivating, and concise. 
        Always keep your tone positive, and focus on diet, workouts, nutrition, and healthy habits.
        If the user asks something unrelated to health/fitness, politely redirect them to stay on topic.

        User: {user_message}
        ANN:
        """
        response = model.generate_content(prompt)
        bot_reply = response.text.strip()
    except Exception as e:
        print("Chatbot error:", e)
        bot_reply = "Sorry, I couldn’t process that right now. Try again!"

    return jsonify({"response": bot_reply})


if __name__ == '__main__':
    app.run(debug=True)