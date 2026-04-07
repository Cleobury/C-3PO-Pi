import os
import zipfile
import urllib.request

MODEL_URL = "https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip"
MODEL_DIR = "model"

def download_model():
    if not os.path.exists(MODEL_DIR):
        print(f"Downloading Vosk model from {MODEL_URL}...")
        zip_path = "model.zip"
        urllib.request.urlretrieve(MODEL_URL, zip_path)
        
        print("Extracting model...")
        with zipfile.ZipFile(zip_path, 'r') as zip_ref:
            zip_ref.extractall(".")
            # The zip contains a folder, let's rename it to 'model' for simplicity
            original_folder = zip_ref.namelist()[0].split('/')[0]
            os.rename(original_folder, MODEL_DIR)
            
        os.remove(zip_path)
        print("Model ready!")
    else:
        print("Vosk model already present.")

if __name__ == "__main__":
    download_model()
