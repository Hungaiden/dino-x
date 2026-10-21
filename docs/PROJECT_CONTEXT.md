# Lost & Found AI Matching System

## 1. Project Overview

This project is an AI-powered Lost & Found system.

The main purpose of the system is to help users find lost items by automatically analyzing images and matching lost-item posts with found-item posts.

Instead of relying only on keyword search, the system uses computer vision, object detection, image embeddings, metadata and similarity matching.

The system supports two main types of posts:

* `lost`: A user reports an item that they lost.
* `found`: A user reports an item that they found.

The system analyzes uploaded images and attempts to identify the objects inside them.

The detected objects are then converted into image embeddings and stored in a vector database.

When a lost post or found post is created, the system searches for visually and semantically similar objects and generates possible matches.

---

## 2. Main Objective

The core objective is:

> Given a lost-item post and a collection of found-item posts, automatically identify the most likely matching found items.

The system should combine multiple signals instead of relying on only one model.

Potential signals include:

* Image similarity
* Object category
* Object attributes
* Dominant color
* Text description
* Location
* Event time

The final result is a ranked list of possible matches.

---

## 3. Main User Flow

### Lost Item

```text
User
  ↓
Create Lost Post
  ↓
Upload Images
  ↓
Store Images
  ↓
AI Object Detection
  ↓
Extract Detected Objects
  ↓
Crop Objects
  ↓
Generate Image Embeddings
  ↓
Store Embeddings
  ↓
Search Similar Found Objects
  ↓
Calculate Matching Score
  ↓
Return Matching Suggestions
```

### Found Item

```text
User
  ↓
Create Found Post
  ↓
Upload Images
  ↓
Store Images
  ↓
AI Object Detection
  ↓
Extract Detected Objects
  ↓
Crop Objects
  ↓
Generate Image Embeddings
  ↓
Store Embeddings
  ↓
Search Similar Lost Objects
  ↓
Calculate Matching Score
  ↓
Return Matching Suggestions
```

---

## 4. Important Design Principle

The user provides raw information.

The AI system derives additional information.

### User-provided information

* Post type
* Category
* Title
* Description
* Images
* Location
* Event time
* Optional item attributes

### AI-generated information

* Detected objects
* Object labels
* Detection confidence
* Bounding boxes
* Cropped object images
* Dominant color
* Automatically generated object description
* Image embeddings
* Similarity scores

The user should not manually enter AI-generated information.

---

## 5. Main Technologies

### Backend

* Python
* FastAPI
* SQLModel
* Pydantic
* Alembic

### Database

* PostgreSQL
* pgvector
* PostGIS

### Storage

* MinIO
* S3-compatible object storage

### AI

* DINO-X or equivalent object detection model
* Image embedding model
* Vector similarity search
* Optional NLP/text processing

### Frontend

* React

### Infrastructure

* Docker
* Docker Compose

---

## 6. Project Scope

The project should prioritize a working end-to-end demonstration.

The most important flow is:

```text
Create Lost/Found Post
        ↓
Upload Image
        ↓
Detect Object
        ↓
Crop Object
        ↓
Generate Embedding
        ↓
Find Similar Object
        ↓
Calculate Match Score
        ↓
Show Matching Result
```

Avoid implementing unnecessary features before the core AI matching pipeline works.

---

## 7. MVP Goal

The minimum successful demo should allow:

1. User creates a lost post.
2. User uploads one or more images.
3. System detects the main object.
4. System stores the detected object.
5. System generates an image embedding.
6. User creates a found post with an image of a similar object.
7. System compares the objects.
8. System returns the found post as a possible match.
9. The UI displays the matching score and relevant information.

This end-to-end pipeline is more important than implementing a large number of secondary features.
