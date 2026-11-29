# TASK: Build a Modular, Pluggable B2B Marketplace & AI Business Growth Engine

## OVERVIEW & OBJECTIVE
Build a highly modular, decoupled, enterprise-grade B2B Marketplace & AI Business Intelligence microservice module for CogniReach AI. This module MUST be architected as a standalone plug-and-play feature (pluggable via API/SDK into any existing web platform or enterprise CRM) while seamlessly integrating into CogniReach AI's current stack (Next.js 15 App Router, Python FastAPI, PostgreSQL with pgvector, and Redis/Celery).

The core objective is to allow B2B users to list products/services/assets for sale or purchase, while an autonomous background AI engine continuously enriches internal company intelligence from legal public web sources, calculates embedding similarity against user business descriptions, and generates ranked, actionable business development opportunities.

---

## ARCHITECTURE & TECHNICAL STACK REQUIREMENTS

1. **Backend Framework:** Python FastAPI (REST APIs & Background Async Tasks)
2. **Database:** PostgreSQL with `pgvector` extension for semantic search and recommendation matching.
3. **Queue / Background Workers:** Redis + Celery / ARQ for background web scraping, data enrichment, and AI vector matching.
4. **AI & Embedding Models:** OpenAI (`text-embedding-3-small` / `gpt-4o-mini`) or local Qwen2.5/LlamaIndex embedding pipeline for intent and gap analysis.
5. **Frontend UI Component:** Next.js 15 (React 19, Tailwind CSS, Shadcn UI) designed as a self-contained feature sub-module (`/dashboard/marketplace` and `/dashboard/growth-engine`).

---

## CORE MODULE SPECIFICATIONS

### MODULE 1: Standalone B2B Marketplace (Buy/Sell & Matchmaking)
- **Data Models:**
  - `marketplace_listings`: `id`, `user_id`, `company_id`, `listing_type` (ENUM: `sell`, `buy`), `title`, `category`, `description`, `pricing_model`, `target_icp`, `embedding` (vector(1536)), `status` (`active`, `paused`, `closed`), `created_at`, `updated_at`.
  - `marketplace_deals`: `id`, `buyer_id`, `seller_id`, `listing_id`, `status` (`inquiry`, `negotiating`, `closed_won`), `created_at`.
- **Key API Endpoints:**
  - `POST /api/v1/marketplace/listings` (Create new buy/sell listing + auto-generate embedding)
  - `GET /api/v1/marketplace/listings` (Filterable, paginated listings with semantic search)
  - `GET /api/v1/marketplace/matches/{listing_id}` (Vector similarity matching against buyers/sellers)
  - `POST /api/v1/marketplace/inquire` (Initiate transaction/inquiry pipeline)

### MODULE 2: Autonomous Intelligence & Data Enrichment Moat
- **Autonomous Background Worker:**
  - Implement a Redis/Celery worker that accepts domain names / company profiles and executes legal web enrichment via public APIs (e.g., Hunter.io, Apollo, Google Custom Search API, public domain crawlers).
  - **Data Retention & Privacy Compliance:** Store all publicly retrieved metadata, company tech stack, scraped offerings, and gap analysis into `company_intelligence` database table to continuously build CogniReach AI's internal data moat.
- **Data Models:**
  - `company_intelligence`: `id`, `domain`, `company_name`, `industry`, `employee_count`, `tech_stack` (JSONB), `scraped_raw_text`, `business_summary`, `summary_embedding` (vector(1536)), `last_enriched_at`.

### MODULE 3: AI Business Development & Opportunity Engine
- **Logic:**
  - When a user updates their "Business Description" in their profile, an async job is triggered.
  - The AI engine converts the business description into a dense vector embedding and queries both `marketplace_listings` and `company_intelligence` using `pgvector` cosine distance.
  - It uses LLM synthesis to rank matches by relevancy score (0–100%) and generates structured, step-by-step Business Development Recommendations.
- **Data Models:**
  - `growth_recommendations`: `id`, `company_id`, `target_company_id`, `match_score` (float), `match_reason`, `recommended_action`, `suggested_pitch`, `status` (`new`, `saved`, `dismissed`), `created_at`.
- **Key API Endpoints:**
  - `POST /api/v1/growth/analyze` (Trigger business profile analysis & matchmaking)
  - `GET /api/v1/growth/recommendations` (Fetch ranked list of AI-driven growth recommendations)

---

## REQUIRED DELIVERABLES & STEP-BY-STEP IMPLEMENTATION PLAN

Please write and implement the full production code in the codebase as follows:

1. **Database Schema & Migrations:**
   - Create SQL migration files (or SQLAlchemy/Prisma models) initializing `pgvector` and creating `marketplace_listings`, `marketplace_deals`, `company_intelligence`, and `growth_recommendations` tables with appropriate vector indexes (HNSW or IVFFlat).

2. **Backend API & Service Layer (Python FastAPI):**
   - Implement `app/services/marketplace_service.py` for CRUD operations and vector similarity queries.
   - Implement `app/services/enrichment_service.py` using HTTP client / BeautifulSoup / Public API adapters for asynchronous background scraping and enrichment.
   - Implement `app/services/growth_engine_service.py` for semantic matching, prompt engineering, and LLM recommendation generation.
   - Implement all REST routers under `/api/v1/` with proper Pydantic schemas and OpenAPI docs.

3. **Background Worker / Queue System:**
   - Implement Celery/ARQ tasks for continuous background scraping, dataset moat expansion, and automated recommendation updates.

4. **Frontend UI Components (Next.js 15 + Tailwind CSS):**
   - Create clean, modern, responsive UI pages:
     - `/dashboard/marketplace`: Tabbed interface for "Buy Requests", "Sell Offerings", and "Create Listing Modal". Includes filter bar and "AI Smart Match" button.
     - `/dashboard/growth-engine`: AI Business Advisor view showing user's current business profile, AI analysis progress bar, and ranked cards of "High-Probability Business Opportunities" with action buttons ("Connect", "Send AI Pitch", "Save").

5. **Standalone API Middleware / Pluggable SDK Export:**
   - Expose an SDK interface file (`sdk/cognireach_marketplace_sdk.py` or `.js`) so that this entire marketplace & match engine can be embedded into third-party apps via simple API Key authentication (`X-CogniReach-API-Key`).

---

## CODE QUALITY & RUNTIME INSTRUCTIONS
- Code MUST be complete, fully working, and free of placeholders or TODO comments.
- Ensure proper error handling, logging, rate limiting on APIs, and CORS handling for third-party embeds.
- Verify end-to-end functionality by running database migrations, spinning up backend routes, and rendering frontend components.