Main prompts using AI for:

- Define the structure myself and ask AI to help me create an AGENT.md to create clear instructions for this project.
- Use AI to build small features, review the code and improve myself based upon the output. Features done in the following order where AI is used to build a specific feature each time:
    ### Database
    - Create a db instance in the docker compose with alembic (define models in api) and a seperate instance to apply the migrations. 
    - Add pgadmin to the docker compose with no admin login and automatically logged in into the database server present in the docker compose. Keep the config for the database connection within the docker compose.
    - Add created_at and finished_at to the datamodel and rune alembic upgrade.
    - Fixed the database connection based on fastapi documentation (**done by hand**)

    ### Rabbitmq
    - Add rabbitmq instance with ui to the docker compose.

    ### Api
    - Add crud and two endpoints, one to get all the jobs with limit and offset and one to just get a job based on unique_id part of the code is already there (**part of the code was already written**).
    - Add the fastapi instance as docker image to the docker compose, make sure you have a build fase. (**added instruction to remove hot reload to prevent complexity**)
    - Review the docker image just created for security and efficiency, especially check user rights and root access.
    - To the api add a create endpoint for creating a job. Make sure of the following:
        - that the database entry is created first (status = pending)
        - that the message send to rabbitmq is done next, also a check if the queue exists (call it jobs). Place the code for this in a seperate folder called services.
        - Make a note in the endpoint that it atomicity is not guarenteed, avoided outbox pattern to avoid complexity.