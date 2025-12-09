# 📊 Filmyie Demo — Data Cleaning & Interactive Analytics Dashboard  
**Built during my Data Analyst Internship at Filmyie**

This project is a **demo version** of the internal dashboard I developed during my internship at **Filmyie**, where I worked on cleaning raw order data, transforming it into structured analytics outputs, and building an interactive Streamlit dashboard for business insights.

🚀 **Live Demo:** https://filmyiedemo.streamlit.app/  
🔐 **Demo PIN:** `123456`  
📁 **GitHub Repo:** https://github.com/chitra-codes/filmyie_demo  
📂 **Project Folder Name:** `filmyie_demo`

> **Note:**  
> This public demo **does not include real customer data**.  
> All customer names, emails, and phone numbers are replaced with **test / dummy values** to protect privacy.  
> Product and order-related business data is kept intact for demonstration purposes.

---

## 📌 Project Overview

The Filmyie Demo Dashboard is a **complete end-to-end data analysis solution**:

### ✔ 1. **Raw Data Upload**
Users can upload a Shopify-style orders export (`.csv` or `.xlsx`).  
The system validates column formats against the official Filmyie export structure.

### ✔ 2. **Automated Cleaning Pipeline**
A Python cleaning pipeline (`cleaning_pipeline.py`) automatically:
- Removes duplicates  
- Fixes date formats  
- Standardizes text fields  
- Cleans numeric fields (amounts, quantities, phone numbers)  
- Splits orders & line items as needed  
- Outputs:
  - Cleaned orders dataset  
  - Removed/invalid rows log  
  - Ready-to-analyze structured files  

### ✔ 3. **Interactive Streamlit Dashboard**
Includes:
- **Cleaned Data Viewer** with pagination  
- **Fully interactive Analysis Tabs**:
  - Top Customers  
  - Top Products  
  - Monthly Trends  
  - State-wise Revenue  
  - Payment Method Split  
  - Derived Order Status Breakdown  
- Auto-generated insights  
- Download options (CSV / Excel)

### ✔ 4. **Business Metrics Included**
- Total Orders  
- Net Revenue  
- AOV (Average Order Value)  
- Delivered / Cancelled / Refunded counts  
- COD vs Prepaid segmentation  
- Regional performance  

---

## 🏗️ Project Structure

```
filmyie_demo/
│
├── app/
│   ├── streamlit_app.py          # Main dashboard application
│
├── data/
│   ├── Filmyie_orders_export_dummy.csv # Template structure (no real customer data)
│   └── Filmyie_orders_upload.csv # Latest uploaded raw file
│
├── output/
│   ├── cleaned_orders.csv        # Final cleaned output
│   ├── removed_rows.csv          # Rows removed during cleaning
│   ├── cleaned_lineitems.csv     # Optional line-items output
│   ├── Filmyie_CleanedAnalysis_Dashboard.xlsx
│   └── removed_rows.csv 
│
├── cleaning_pipeline.py          # Cleaning Script
├── README.md
├── requirements.txt
└── .gitignore
```

---

## 🧼 Cleaning Pipeline — Summary of Logic

The cleaning pipeline performs the following:

### 🔧 Standardization
- Normalize name, email, phone fields  
- Standardize case for state, product names  
- Remove whitespace & invalid characters  
- Convert dates to `YYYY-MM-DD`

### 🧹 Data Fixes
- Remove malformed rows  
- Extract numeric values from strings  
- Flatten nested fields  
- Identify & isolate duplicates

### 📤 Output files created
- `cleaned_orders.csv`  
- `cleaned_lineitems.csv`  
- `removed_rows.csv`

---

## 📊 Dashboard Features (Streamlit)

### Key Metrics Section
- Total Orders  
- Total Revenue (net: delivered – refunds)  
- AOV (Delivered)  
- Delivered / Cancelled / Refunded counts  

### Visualizations
- **Monthly Revenue Trend**
- **Top Products (Base + Variant collapsed)**
- **Payment Method Breakdown**
- **Order Status Summary**
- **State-wise Revenue**
- **COD Share by State**

### Data Explorer
- Pagination  
- Column auto-detection  
- Smart search  
- Filter by:
  - Date  
  - Payment method  
  - Fulfillment status  

---

## 🔒 Data Privacy Notice (Important)

This repository uses **dummy/test customer details**:

🔹 Names  
🔹 Emails  
🔹 Phone numbers  

These do **not** represent actual Filmyie customers.

All original customer-identifying information is removed to ensure compliance with data privacy requirements.  
Only order-level business metrics remain unchanged for accurate demonstration.

---

## 🏁 Running the Project Locally

### 1. Install dependencies
```bash
pip install -r requirements.txt
```

### 2. Run Streamlit app
```bash
streamlit run app/streamlit_app.py
```

### 3. Upload a raw dataset
The app will:
- Validate columns  
- Run cleaning_pipeline.py  
- Refresh dashboard with cleaned data  

---

## 🌟 About This Project

This project was completed as part of my **Data Analyst Internship at Filmyie**, where I worked on:

- Data cleaning automation  
- Exploratory data analysis  
- Dashboard design principles  
- Real-world e-commerce dataset handling  
- Streamlit-based interactive dashboards  
- Pipeline optimization  

This **demo repository** showcases the public version of the work, with privacy protection measures applied.

---

## 📬 Contact

If you want to discuss the project or collaborate:

**Chitra J**  
GitHub: https://github.com/chitra-codes