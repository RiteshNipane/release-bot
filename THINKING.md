# My Thinking

I wanted Release Bot to be something a film or music studio could use regularly, not just something that works during a demo. I also took inspiration from another one of your challenges about idea generation and included a feature that generates YouTube titles, descriptions and hashtags.

I chose YouTube RSS feeds because they don't need an API key for detecting uploads. I used JSON files to track processed videos, pending approvals and release history because I didn't think a database was necessary at this scale.

To build the project, I used HybridCoder, another project of mine. I used Gemini as the planner, NVIDIA NIM as the critic and a locally running Qwen 7B Q4 model as the worker that writes the code.

I added a backup AI provider in case the primary one fails or hits its rate limit. If both fail, the bot can still send a basic announcement. Manual approval gives the studio control over what gets posted.

I tested most of the features myself, including Discord and Telegram delivery, manual approval and the live dashboard. I also ran the automated pytest tests.

I left out multilingual posts and a full Discord approval bot to keep the project manageable. Next, I'd improve delivery recovery and make configuration and approvals easier through a web interface.

The main thing I learned was that writing code is only part of the job. Testing and getting everything to work together matter just as much.
