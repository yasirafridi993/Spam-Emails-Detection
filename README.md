# Spam Emails Detection

## Overview

This project uses machine learning to classify emails as spam or non-spam. It processes raw email text, converts text into numerical features, and trains a Logistic Regression model.

## Dataset

The dataset contains email text and a binary spam label:

| Column | Description |
|---|---|
| `text` | Email content |
| `spam` | Label where `1` means spam and `0` means not spam |

## Data Cleaning

The following preprocessing steps are applied:

- Remove rows containing missing values
- Convert text to lowercase
- Remove numbers and special characters
- Remove extra spaces
- Remove duplicate emails
- Reset the dataframe index

## Model Development

1. Split the dataset into 80% training data and 20% testing data
2. Convert email text into a bag-of-words representation using `CountVectorizer`
3. Train a Logistic Regression classifier
4. Generate predictions for the test dataset

## Model Performance

The model achieved an accuracy of approximately **99.18%** on the test dataset.

## Technologies Used

- Python
- Pandas
- Scikit-learn
- Matplotlib
- Seaborn
- Jupyter Notebook

## Project Files

| File | Description |
|---|---|
| `emails.csv` | Email dataset |
| `spam_emails_detetction.ipynb` | Data cleaning and model training notebook |
| `model/spam_email_model.pickle` | Saved trained spam detection pipeline |
| `model/columns.json` | Input column information |
| `README.md` | Project documentation |

## Installation

```bash
pip install pandas scikit-learn matplotlib seaborn
```

## Usage

1. Open `spam_emails_detetction.ipynb` in Jupyter Notebook.
2. Run all cells in order.
3. Review the model accuracy displayed in the final output.