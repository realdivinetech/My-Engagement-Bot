#!/usr/bin/env python3
"""
Test script to simulate Twitter link drop detection and processing.
"""

import asyncio
import sys
import os

# Add the current directory to the path so we can import bot modules
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from bot.utils.validators import validate_twitter_link
from bot.database.db_manager import DatabaseManager
from bot.handlers.message_handlers import MessageHandlers
from telegram import Update, Message, Chat, User
from telegram.ext import ContextTypes


async def test_validation():
    """Test Twitter link validation."""
    print("Testing Twitter link validation...")

    test_links = [
        "https://twitter.com/user/status/1234567890",
        "https://x.com/user/status/1234567890",
        "twitter.com/user/status/1234567890",
        "x.com/user/status/1234567890",
        "https://www.twitter.com/user/status/1234567890",
        "https://www.x.com/user/status/1234567890",
        "www.twitter.com/user/status/1234567890",
        "www.x.com/user/status/1234567890",
        "https://twitter.com/user",
        "https://x.com/user",
        "twitter.com/user",
        "x.com/user",
        "not a link",
        "https://google.com",
    ]

    for link in test_links:
        result = validate_twitter_link(link)
        print(f"Link: {link} -> Valid: {result}")


async def test_message_handling():
    """Test message handling with a mock Twitter link message."""
    print("\nTesting message handling...")

    # Initialize database and handlers
    db_manager = DatabaseManager('./data/bot.db')
    await db_manager.init_db()

    handlers = MessageHandlers(db_manager)

    # Create mock objects
    user = User(id=123456, is_bot=False, first_name="Test", username="testuser")
    chat = Chat(id=-1001234567890, type="supergroup", title="Test Group")
    message = Message(
        message_id=1,
        date=None,
        chat=chat,
        from_user=user,
        text="https://twitter.com/testuser/status/1234567890",
        reply_to_message=None,
        edit_date=None,
        entities=None,
        caption_entities=None,
        audio=None,
        document=None,
        photo=None,
        sticker=None,
        video=None,
        video_note=None,
        voice=None,
        caption=None,
        contact=None,
        location=None,
        venue=None,
        animation=None,
        dice=None,
        game=None,
        poll=None,
        via_bot=None,
        forward_from=None,
        forward_from_chat=None,
        forward_from_message_id=None,
        forward_signature=None,
        forward_sender_name=None,
        forward_date=None,
        reply_markup=None,
        web_app_data=None,
        button_text=None,
        is_topic_message=False,
        message_thread_id=None,
        is_automatic_forward=False,
        has_protected_content=False,
        media_group_id=None,
        text_html=None,
        text_markdown=None,
        text_markdown_v2=None,
        sender_chat=None,
        is_from_offline=None,
        business_connection_id=None,
        author_signature=None,
        show_caption_above_media=None,
        has_media_spoiler=None,
        media_group_id_for_current_media=None,
        effect_id=None,
        invert_media=None,
        paid_media=None,
        giveaway=None,
        giveaway_winners=None,
        giveaway_completed=None,
        forward_origin=None,
        reply_to_story=None,
        boost_added=None,
        sender_boost_count=None,
        sender_business_bot=None,
        business_connection=None,
        voice_chat_scheduled=None,
        voice_chat_started=None,
        voice_chat_ended=None,
        voice_chat_participants_invited=None,
        video_chat_scheduled=None,
        video_chat_started=None,
        video_chat_ended=None,
        video_chat_participants_invited=None,
        web_app=None,
        reply_markup_html=None,
        reply_markup_json=None,
        external_reply=None,
        quote=None,
        link_preview_options=None,
        custom_emoji_sticker_set_name=None,
        story=None,
        boost_count=None,
        chat_background_set=None,
        forum_topic_created=None,
        forum_topic_closed=None,
        forum_topic_reopened=None,
        forum_topic_edited=None,
        general_forum_topic_hidden=None,
        general_forum_topic_unhidden=None,
        giveaway_launched=None,
        chat_shared=None,
        users_shared=None,
        write_access_allowed=None,
        passport_data=None,
        proximity_alert_triggered=None,
        boost_added_by=None,
        chat_boost_added=None,
        chat_boost_removed=None,
        chat_boost_source=None,
        giveaway_created=None,
        giveaway_started=None,
        giveaway_stopped=None,
        giveaway_completed_by=None,
        invoice=None,
        successful_payment=None,
        refunded_payment=None,
        stopped_poll=None,
        shipping_query=None,
        pre_checkout_query=None,
        chosen_inline_result=None,
        inline_query=None,
        callback_query=None,
        shipping_query_answered=None,
        pre_checkout_query_answered=None,
        my_chat_member=None,
        chat_member=None,
        chat_join_request=None,
        chat_boost=None,
        removed_chat_boost=None,
    )

    update = Update(update_id=1, message=message)
    context = ContextTypes.DEFAULT_TYPE()

    try:
        await handlers.handle_message(update, context)
        print("Message handled successfully.")
    except Exception as e:
        print(f"Error handling message: {e}")
        import traceback
        traceback.print_exc()


async def main():
    await test_validation()
    await test_message_handling()


if __name__ == "__main__":
    asyncio.run(main())
